#include "nnue.h"

#include <cstdio>
#include <cstring>
#include <vector>

#if defined(__AVX2__)
#include <immintrin.h>
#endif

namespace chess {
namespace nnue {

namespace {

// Format du fichier (petit-boutiste) :
//   "TDNN", version (u32), entrees (u32), neurones caches H (u32),
//   nombre de sorties B (u32, version 2 seulement ; 1 en version 1),
//   poids de l'accumulateur int16 [INPUTS][H], biais int16 [H],
//   poids de sortie int16 [B][2 * H], biais de sortie int32 [B].
constexpr int MAX_PIECES = 32;

struct Network {
    int hidden = 0;
    int buckets = 1;
    std::vector<std::int16_t> feature_weights;  // [INPUTS][hidden]
    std::vector<std::int16_t> feature_bias;     // [hidden]
    std::vector<std::int16_t> output_weights;   // [buckets][2 * hidden]
    std::vector<std::int32_t> output_bias;      // [buckets]
};

Network network;
bool loaded = false;
bool enabled = true;

void update_active() { detail::active_flag = loaded && enabled; }

// Indice de l'entree allumee par `piece` en `sq`, vue par `perspective`.
inline int feature(Color perspective, int piece, int sq) {
    if (perspective == WHITE) return piece * 64 + sq;
    // Vue des Noirs : couleurs echangees, plateau retourne verticalement.
    int relative = (1 - int(color_of(piece))) * 6 + int(type_of(piece));
    return relative * 64 + (sq ^ 56);
}

inline const std::int16_t* feature_row(int index) {
    return network.feature_weights.data() + std::size_t(index) * network.hidden;
}

// Les boucles sont ecrites pour une taille H connue a la compilation (le
// compilateur les vectorise sans reste) ; chaque fonction publique choisit
// l'instance qui correspond au reseau charge.

// Somme de clamp(v, 0, QA)^2 * w sur H neurones. Les poids exportes sont
// bornes a 127 en valeur absolue : v * w tient sur 16 bits et v * w * v sur
// 32 bits, mais pas la somme complete. On somme donc par blocs de 64 en 32 bits
// (64 * 255 * 255 * 127 < 2^31), boucle que le compilateur vectorise, puis les
// blocs en 64 bits.
#if defined(__AVX2__)
// Meme calcul, exact, en instructions AVX2 : `madd` multiplie et additionne par
// paires en une fois, ce que le compilateur ne trouve pas seul. Chaque voie de
// 32 bits recoit H / 8 termes d'au plus 127 * 255 * 255 : sous 2^31 jusqu'a
// H = 2048.
template <int H>
inline std::int64_t screlu_dot(const std::int16_t* values, const std::int16_t* weights) {
    static_assert(H % 16 == 0 && H <= 2048, "taille de couche cachee non geree");
    const __m256i zero = _mm256_setzero_si256();
    const __m256i qa = _mm256_set1_epi16(QA);
    __m256i sums = zero;
    for (int i = 0; i < H; i += 16) {
        __m256i v = _mm256_loadu_si256(reinterpret_cast<const __m256i*>(values + i));
        __m256i w = _mm256_loadu_si256(reinterpret_cast<const __m256i*>(weights + i));
        v = _mm256_min_epi16(_mm256_max_epi16(v, zero), qa);
        sums = _mm256_add_epi32(sums, _mm256_madd_epi16(_mm256_mullo_epi16(v, w), v));
    }
    std::int32_t lanes[8];
    _mm256_storeu_si256(reinterpret_cast<__m256i*>(lanes), sums);
    std::int64_t sum = 0;
    for (std::int32_t lane : lanes) sum += lane;
    return sum;
}
#else
template <int H>
inline std::int64_t screlu_dot(const std::int16_t* values, const std::int16_t* weights) {
    constexpr int BLOCK = 64;
    static_assert(H % BLOCK == 0, "la couche cachee doit etre un multiple de 64");
    std::int64_t sum = 0;
    for (int start = 0; start < H; start += BLOCK) {
        std::int32_t part = 0;
        for (int i = start; i < start + BLOCK; ++i) {
            std::int16_t v = values[i] < 0 ? std::int16_t(0) : (values[i] > QA ? std::int16_t(QA) : values[i]);
            std::int16_t vw = std::int16_t(v * weights[i]);
            part += std::int32_t(vw) * v;
        }
        sum += part;
    }
    return sum;
}
#endif

template <int H>
void refresh_impl(Accumulator& acc, const int* board) {
    for (int c = 0; c < 2; ++c) {
        std::int16_t* values = acc.values[c];
        std::memcpy(values, network.feature_bias.data(), sizeof(std::int16_t) * H);
        for (int sq = 0; sq < 64; ++sq) {
            if (board[sq] == NO_PIECE) continue;
            const std::int16_t* row = feature_row(feature(Color(c), board[sq], sq));
            for (int i = 0; i < H; ++i) values[i] = std::int16_t(values[i] + row[i]);
        }
    }
}

template <int H>
void apply_impl(const Accumulator& src, Accumulator& dst, const Delta& delta) {
    for (int c = 0; c < 2; ++c) {
        const std::int16_t* from = src.values[c];
        std::int16_t* to = dst.values[c];
        const std::int16_t* add[4];
        const std::int16_t* sub[4];
        for (int k = 0; k < delta.adds; ++k) add[k] = feature_row(feature(Color(c), delta.add_piece[k], delta.add_square[k]));
        for (int k = 0; k < delta.subs; ++k) sub[k] = feature_row(feature(Color(c), delta.sub_piece[k], delta.sub_square[k]));
        // Cas courants en une seule passe : coup calme, prise.
        if (delta.adds == 1 && delta.subs == 1) {
            for (int i = 0; i < H; ++i) to[i] = std::int16_t(from[i] + add[0][i] - sub[0][i]);
        } else if (delta.adds == 1 && delta.subs == 2) {
            for (int i = 0; i < H; ++i) to[i] = std::int16_t(from[i] + add[0][i] - sub[0][i] - sub[1][i]);
        } else {
            std::memcpy(to, from, sizeof(std::int16_t) * H);
            for (int k = 0; k < delta.adds; ++k)
                for (int i = 0; i < H; ++i) to[i] = std::int16_t(to[i] + add[k][i]);
            for (int k = 0; k < delta.subs; ++k)
                for (int i = 0; i < H; ++i) to[i] = std::int16_t(to[i] - sub[k][i]);
        }
    }
}

template <int H>
int evaluate_impl(const Accumulator& acc, Color side_to_move, int bucket) {
    const std::int16_t* us = acc.values[side_to_move];
    const std::int16_t* them = acc.values[~side_to_move];
    const std::int16_t* w = network.output_weights.data() + std::size_t(bucket) * 2 * H;
    std::int64_t sum = screlu_dot<H>(us, w) + screlu_dot<H>(them, w + H);
    // Echelle QA * QA * QB -> QA * QB, puis biais, puis centipions. Division
    // entiere tronquee vers zero, comme l'export Python (tools/train_nnue768.py).
    sum = sum / QA + network.output_bias[bucket];
    return int(sum * SCALE / (std::int64_t(QA) * QB));
}

template <typename T>
bool read_array(std::FILE* f, T* data, std::size_t count) {
    return std::fread(data, sizeof(T), count, f) == count;
}

}  // namespace

bool detail::active_flag = false;

int hidden() { return network.hidden; }

bool load(const std::string& path, std::string& error) {
    std::FILE* f = std::fopen(path.c_str(), "rb");
    if (!f) {
        error = "fichier introuvable : " + path;
        return false;
    }
    // Lecture dans une copie : un fichier tronque ne doit pas abimer le
    // reseau deja charge.
    Network net;
    char magic[4];
    std::uint32_t header[3];
    std::uint32_t buckets = 1;
    bool ok = read_array(f, magic, 4) && read_array(f, header, 3);
    if (ok && header[0] == 2) ok = read_array(f, &buckets, 1);
    if (ok && (std::memcmp(magic, "TDNN", 4) != 0 || (header[0] != 1 && header[0] != 2))) {
        error = "format de reseau inconnu";
        ok = false;
    } else if (ok && (header[1] != INPUTS || (header[2] != 256 && header[2] != 512))) {
        error = "architecture non geree par le moteur (" + std::to_string(header[1]) + " -> " +
                std::to_string(header[2]) + ", attendu 768 -> 256 ou 512)";
        ok = false;
    } else if (ok && (buckets < 1 || buckets > std::uint32_t(MAX_PIECES))) {
        error = "nombre de sorties non gere (" + std::to_string(buckets) + ")";
        ok = false;
    } else if (ok) {
        net.hidden = int(header[2]);
        net.buckets = int(buckets);
        net.feature_weights.resize(std::size_t(INPUTS) * net.hidden);
        net.feature_bias.resize(net.hidden);
        net.output_weights.resize(2 * std::size_t(net.hidden) * net.buckets);
        net.output_bias.resize(net.buckets);
        ok = read_array(f, net.feature_weights.data(), net.feature_weights.size()) &&
             read_array(f, net.feature_bias.data(), net.feature_bias.size()) &&
             read_array(f, net.output_weights.data(), net.output_weights.size()) &&
             read_array(f, net.output_bias.data(), net.output_bias.size());
        char extra;
        if (ok && std::fread(&extra, 1, 1, f) != 0) ok = false;
        if (!ok) error = "taille de fichier inattendue";
    } else {
        error = "en-tete illisible";
    }
    std::fclose(f);
    if (!ok) return false;
    network = std::move(net);
    loaded = true;
    update_active();
    return true;
}

void set_enabled(bool value) {
    enabled = value;
    update_active();
}

void refresh(Accumulator& acc, const int* board) {
    if (network.hidden == 512) refresh_impl<512>(acc, board);
    else refresh_impl<256>(acc, board);
}

void apply(const Accumulator& src, Accumulator& dst, const Delta& delta) {
    if (network.hidden == 512) apply_impl<512>(src, dst, delta);
    else apply_impl<256>(src, dst, delta);
}

int evaluate(const Accumulator& acc, Color side_to_move, int piece_count) {
    // Tranches egales de nombre de pieces : avec 8 sorties, 1-4, 5-8, ..., 29-32.
    int bucket = (piece_count - 1) * network.buckets / MAX_PIECES;
    return network.hidden == 512 ? evaluate_impl<512>(acc, side_to_move, bucket)
                                 : evaluate_impl<256>(acc, side_to_move, bucket);
}

}  // namespace nnue
}  // namespace chess
