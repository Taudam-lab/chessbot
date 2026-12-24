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
// Version 4 (couches ; la 3 est celle des zones du roi) : l'en-tete se poursuit par L2 et L3 (u32), et apres les
// biais de l'accumulateur viennent, pour les B tranches a la suite a chaque fois :
//   int8 [L2][H], biais int32 [L2], int16 [L3][2 * L2], biais int32 [L3],
//   int16 [L3], biais int32 [1].
constexpr int MAX_PIECES = 32;

struct Network {
    int hidden = 0;
    int buckets = 1;
    std::vector<std::int16_t> feature_weights;  // [INPUTS][hidden]
    std::vector<std::int16_t> feature_bias;     // [hidden]
    std::vector<std::int16_t> output_weights;   // [buckets][2 * hidden]
    std::vector<std::int32_t> output_bias;      // [buckets]
    // Variante a couches, poids ranges pour le calcul vectoriel.
    bool layered = false;
    std::vector<std::int8_t> w1;   // [buckets][hidden / 4][L2][4]
    std::vector<std::int32_t> b1;  // [buckets][L2]
    std::vector<std::int16_t> w2;  // [buckets][L2][L3][2] : entrees par paires
    std::vector<std::int32_t> b2;  // [buckets][L3]
    std::vector<std::int16_t> w3;  // [buckets][L3]
    std::vector<std::int32_t> b3;  // [buckets]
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

// Entrees de la premiere petite couche : H / 2 octets par camp.
template <int H>
inline void pairwise(const std::int16_t* values, std::uint8_t* out) {
#if defined(__AVX2__)
    static_assert(H % 64 == 0, "taille de couche cachee non geree");
    const __m256i zero = _mm256_setzero_si256(), qa = _mm256_set1_epi16(QA);
    const auto product = [&](int i) {
        __m256i a = _mm256_loadu_si256(reinterpret_cast<const __m256i*>(values + i));
        __m256i b = _mm256_loadu_si256(reinterpret_cast<const __m256i*>(values + i + H / 2));
        a = _mm256_min_epi16(_mm256_max_epi16(a, zero), qa);
        b = _mm256_min_epi16(_mm256_max_epi16(b, zero), qa);
        return _mm256_srli_epi16(_mm256_mullo_epi16(a, b), 9);  // 255 * 255 / 512 = 127
    };
    for (int i = 0; i < H / 2; i += 32) {
        const __m256i packed = _mm256_packus_epi16(product(i), product(i + 16));
        _mm256_storeu_si256(reinterpret_cast<__m256i*>(out + i), _mm256_permute4x64_epi64(packed, 0xD8));
    }
#else
    const auto clamp = [](int v) { return v < 0 ? 0 : v > QA ? QA : v; };
    for (int i = 0; i < H / 2; ++i) out[i] = std::uint8_t(clamp(values[i]) * clamp(values[i + H / 2]) >> 9);
#endif
}

#if defined(__AVX2__)
// Positions des bits a 1 de chaque octet, pour lister les groupes non nuls.
struct BitTable {
    std::uint16_t positions[256][8];
    BitTable() {
        for (int mask = 0; mask < 256; ++mask) {
            int n = 0;
            for (int bit = 0; bit < 8; ++bit)
                if (mask >> bit & 1) positions[mask][n++] = std::uint16_t(bit);
            while (n < 8) positions[mask][n++] = 0;
        }
    }
};
const BitTable BITS;
#endif

template <int H>
int evaluate_layers(const Accumulator& acc, Color side_to_move, int bucket) {
    std::uint8_t in[H];
    pairwise<H>(acc.values[side_to_move], in);
    pairwise<H>(acc.values[~side_to_move], in + H / 2);
    const std::int8_t* w1 = network.w1.data() + std::size_t(bucket) * H * L2;
    const std::int32_t* b1 = network.b1.data() + bucket * L2;
    const std::int16_t* w2 = network.w2.data() + bucket * 2 * L2 * L3;
    const std::int32_t* b2 = network.b2.data() + bucket * L3;
    const std::int16_t* w3 = network.w3.data() + bucket * L3;
    std::int64_t total = network.b3[bucket];
#if defined(__AVX2__)
    const auto load = [](const void* p) { return _mm256_loadu_si256(static_cast<const __m256i*>(p)); };
    const __m256i zero = _mm256_setzero_si256(), ones = _mm256_set1_epi16(1), unit = _mm256_set1_epi32(UNIT);
    // La plupart des groupes de 4 entrees sont nuls : on ne multiplie que les autres.
    constexpr int GROUPS = H / 4;
    std::uint16_t groups[GROUPS + 8];
    int count = 0;
    for (int g = 0; g < GROUPS; g += 8) {
        const unsigned mask =
            unsigned(_mm256_movemask_ps(_mm256_castsi256_ps(_mm256_cmpgt_epi32(load(in + 4 * g), zero))));
        _mm_storeu_si128(reinterpret_cast<__m128i*>(groups + count),
                         _mm_add_epi16(_mm_set1_epi16(short(g)),
                                       _mm_loadu_si128(reinterpret_cast<const __m128i*>(BITS.positions[mask]))));
        count += popcount(mask);
    }
    __m256i s0 = load(b1), s1 = load(b1 + 8);
    for (int k = 0; k < count; ++k) {
        std::int32_t group;
        std::memcpy(&group, in + 4 * groups[k], 4);
        const __m256i x = _mm256_set1_epi32(group);
        const std::int8_t* w = w1 + groups[k] * 4 * L2;
        // 2 * 127 * 127 < 2^15 : maddubs ne sature pas.
        s0 = _mm256_add_epi32(s0, _mm256_madd_epi16(_mm256_maddubs_epi16(x, load(w)), ones));
        s1 = _mm256_add_epi32(s1, _mm256_madd_epi16(_mm256_maddubs_epi16(x, load(w + 32)), ones));
    }
    const auto linear = [&](__m256i s) { return _mm256_min_epi32(_mm256_max_epi32(s, zero), unit); };
    const auto square = [&](__m256i s) {
        s = _mm256_min_epi32(_mm256_abs_epi32(s), unit);
        return _mm256_srli_epi32(_mm256_mullo_epi32(s, s), 13);
    };
    const auto narrow = [](__m256i a, __m256i b) { return _mm256_permute4x64_epi64(_mm256_packs_epi32(a, b), 0xD8); };
    std::int32_t pairs[L2];  // 32 activations int16, lues deux par deux
    _mm256_storeu_si256(reinterpret_cast<__m256i*>(pairs), narrow(linear(s0), linear(s1)));
    _mm256_storeu_si256(reinterpret_cast<__m256i*>(pairs + 8), narrow(square(s0), square(s1)));
    __m256i h0 = load(b2), h1 = load(b2 + 8), h2 = load(b2 + 16), h3 = load(b2 + 24);
    for (int i = 0; i < L2; ++i) {
        const __m256i x = _mm256_set1_epi32(pairs[i]);
        const std::int16_t* w = w2 + i * 2 * L3;
        h0 = _mm256_add_epi32(h0, _mm256_madd_epi16(x, load(w)));
        h1 = _mm256_add_epi32(h1, _mm256_madd_epi16(x, load(w + 16)));
        h2 = _mm256_add_epi32(h2, _mm256_madd_epi16(x, load(w + 32)));
        h3 = _mm256_add_epi32(h3, _mm256_madd_epi16(x, load(w + 48)));
    }
    const __m256i top = _mm256_set1_epi32(UNIT * Q2);
    const auto rescale = [&](__m256i h) {
        return _mm256_srai_epi32(_mm256_min_epi32(_mm256_max_epi32(h, zero), top), 9);
    };
    const __m256i sums = _mm256_add_epi32(_mm256_madd_epi16(narrow(rescale(h0), rescale(h1)), load(w3)),
                                          _mm256_madd_epi16(narrow(rescale(h2), rescale(h3)), load(w3 + 16)));
    std::int32_t lanes[8];
    _mm256_storeu_si256(reinterpret_cast<__m256i*>(lanes), sums);
    for (std::int32_t lane : lanes) total += lane;
#else
    std::int32_t mid[2 * L2];
    for (int o = 0; o < L2; ++o) {
        std::int32_t sum = b1[o];
        for (int i = 0; i < H; ++i) sum += in[i] * w1[i / 4 * 4 * L2 + 4 * o + i % 4];
        const std::int32_t size = sum < -UNIT || sum > UNIT ? UNIT : sum < 0 ? -sum : sum;
        mid[o] = sum < 0 ? 0 : size;
        mid[L2 + o] = size * size >> 13;
    }
    for (int o = 0; o < L3; ++o) {
        std::int32_t sum = b2[o];
        for (int i = 0; i < 2 * L2; ++i) sum += mid[i] * w2[i / 2 * 2 * L3 + 2 * o + i % 2];
        sum = sum < 0 ? 0 : sum > UNIT * Q2 ? UNIT * Q2 : sum;
        total += std::int64_t(sum >> 9) * w3[o];
    }
#endif
    return int(total * SCALE / (std::int64_t(UNIT) * Q2));
}

template <typename T>
bool read_array(std::FILE* f, T* data, std::size_t count) {
    return std::fread(data, sizeof(T), count, f) == count;
}

// Petites couches d'un fichier de version 4, reordonnees pour le calcul.
bool read_layers(std::FILE* f, Network& net) {
    const int H = net.hidden, B = net.buckets;
    std::vector<std::int8_t> w1(std::size_t(B) * L2 * H);
    std::vector<std::int16_t> w2(std::size_t(B) * L3 * 2 * L2);
    net.w1.resize(w1.size());
    net.b1.resize(B * L2);
    net.w2.resize(w2.size());
    net.b2.resize(B * L3);
    net.w3.resize(B * L3);
    net.b3.resize(B);
    if (!read_array(f, w1.data(), w1.size()) || !read_array(f, net.b1.data(), net.b1.size()) ||
        !read_array(f, w2.data(), w2.size()) || !read_array(f, net.b2.data(), net.b2.size()) ||
        !read_array(f, net.w3.data(), net.w3.size()) || !read_array(f, net.b3.data(), net.b3.size()))
        return false;
    for (int b = 0; b < B; ++b) {
        for (int o = 0; o < L2; ++o)
            for (int i = 0; i < H; ++i)
                net.w1[std::size_t(b) * H * L2 + i / 4 * 4 * L2 + 4 * o + i % 4] = w1[(std::size_t(b) * L2 + o) * H + i];
        for (int o = 0; o < L3; ++o)
            for (int i = 0; i < 2 * L2; ++i)
                net.w2[b * 2 * L2 * L3 + i / 2 * 2 * L3 + 2 * o + i % 2] = w2[(b * L3 + o) * 2 * L2 + i];
    }
    net.layered = true;
    return true;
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
    std::uint32_t layers[2] = {L2, L3};
    bool ok = read_array(f, magic, 4) && read_array(f, header, 3);
    if (ok && header[0] >= 2) ok = read_array(f, &buckets, 1);
    if (ok && header[0] == 4) ok = read_array(f, layers, 2);
    if (ok && (std::memcmp(magic, "TDNN", 4) != 0 || (header[0] != 1 && header[0] != 2 && header[0] != 4))) {
        error = "format de reseau inconnu";
        ok = false;
    } else if (ok && (header[1] != INPUTS || (header[2] != 256 && header[2] != 512))) {
        error = "architecture non geree par le moteur (" + std::to_string(header[1]) + " -> " +
                std::to_string(header[2]) + ", attendu 768 -> 256 ou 512)";
        ok = false;
    } else if (ok && (layers[0] != L2 || layers[1] != L3)) {
        error = "tailles de couches non gerees par le moteur (attendu 16 et 32)";
        ok = false;
    } else if (ok && (buckets < 1 || buckets > std::uint32_t(MAX_PIECES))) {
        error = "nombre de sorties non gere (" + std::to_string(buckets) + ")";
        ok = false;
    } else if (ok) {
        net.hidden = int(header[2]);
        net.buckets = int(buckets);
        net.feature_weights.resize(std::size_t(INPUTS) * net.hidden);
        net.feature_bias.resize(net.hidden);
        ok = read_array(f, net.feature_weights.data(), net.feature_weights.size()) &&
             read_array(f, net.feature_bias.data(), net.feature_bias.size());
        if (ok && header[0] == 4) {
            ok = read_layers(f, net);
        } else if (ok) {
            net.output_weights.resize(2 * std::size_t(net.hidden) * net.buckets);
            net.output_bias.resize(net.buckets);
            ok = read_array(f, net.output_weights.data(), net.output_weights.size()) &&
                 read_array(f, net.output_bias.data(), net.output_bias.size());
        }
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
    if (network.layered)
        return network.hidden == 512 ? evaluate_layers<512>(acc, side_to_move, bucket)
                                     : evaluate_layers<256>(acc, side_to_move, bucket);
    return network.hidden == 512 ? evaluate_impl<512>(acc, side_to_move, bucket)
                                 : evaluate_impl<256>(acc, side_to_move, bucket);
}

}  // namespace nnue
}  // namespace chess
