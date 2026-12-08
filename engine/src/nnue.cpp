#include "nnue.h"

#include <cstdio>
#include <cstring>
#include <vector>

namespace chess {
namespace nnue {

namespace {

// Format du fichier (petit-boutiste) :
//   "TDNN", version (u32), entrees (u32), neurones caches (u32),
//   poids de l'accumulateur int16 [INPUTS][HIDDEN], biais int16 [HIDDEN],
//   poids de sortie int16 [2 * HIDDEN], biais de sortie int32.
constexpr std::uint32_t FILE_VERSION = 1;

struct Network {
    std::int16_t feature_weights[INPUTS][HIDDEN];
    std::int16_t feature_bias[HIDDEN];
    std::int16_t output_weights[2 * HIDDEN];
    std::int32_t output_bias;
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

// Somme de clamp(v, 0, QA)^2 * w sur HIDDEN neurones. Les poids exportes sont
// bornes a 127 en valeur absolue : v * w tient sur 16 bits et v * w * v sur
// 32 bits, mais pas la somme complete. On somme donc par blocs de 64 en 32 bits
// (64 * 255 * 255 * 127 < 2^31), boucle que le compilateur vectorise, puis les
// blocs en 64 bits.
inline std::int64_t screlu_dot(const std::int16_t* values, const std::int16_t* weights) {
    constexpr int BLOCK = 64;
    static_assert(HIDDEN % BLOCK == 0, "HIDDEN doit etre un multiple de 64");
    std::int64_t sum = 0;
    for (int start = 0; start < HIDDEN; start += BLOCK) {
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

template <typename T>
bool read_array(std::FILE* f, T* data, std::size_t count) {
    return std::fread(data, sizeof(T), count, f) == count;
}

}  // namespace

bool detail::active_flag = false;

bool load(const std::string& path, std::string& error) {
    std::FILE* f = std::fopen(path.c_str(), "rb");
    if (!f) {
        error = "fichier introuvable : " + path;
        return false;
    }
    // Lecture dans une copie : un fichier tronque ne doit pas abimer le
    // reseau deja charge.
    std::vector<Network> buffer(1);
    Network& net = buffer[0];
    char magic[4];
    std::uint32_t header[3];
    bool ok = read_array(f, magic, 4) && read_array(f, header, 3);
    if (ok && (std::memcmp(magic, "TDNN", 4) != 0 || header[0] != FILE_VERSION)) {
        error = "format de reseau inconnu";
        ok = false;
    } else if (ok && (header[1] != INPUTS || header[2] != HIDDEN)) {
        error = "architecture differente de celle du moteur (" + std::to_string(header[1]) + " -> " +
                std::to_string(header[2]) + ")";
        ok = false;
    } else if (ok) {
        ok = read_array(f, &net.feature_weights[0][0], std::size_t(INPUTS) * HIDDEN) &&
             read_array(f, net.feature_bias, HIDDEN) && read_array(f, net.output_weights, 2 * HIDDEN) &&
             read_array(f, &net.output_bias, 1);
        char extra;
        if (ok && std::fread(&extra, 1, 1, f) != 0) ok = false;
        if (!ok) error = "taille de fichier inattendue";
    } else {
        error = "en-tete illisible";
    }
    std::fclose(f);
    if (!ok) return false;
    network = net;
    loaded = true;
    update_active();
    return true;
}

void set_enabled(bool value) {
    enabled = value;
    update_active();
}

void refresh(Accumulator& acc, const int* board) {
    for (int c = 0; c < 2; ++c) {
        std::int16_t* values = acc.values[c];
        std::memcpy(values, network.feature_bias, sizeof(network.feature_bias));
        for (int sq = 0; sq < 64; ++sq) {
            if (board[sq] == NO_PIECE) continue;
            const std::int16_t* row = network.feature_weights[feature(Color(c), board[sq], sq)];
            for (int i = 0; i < HIDDEN; ++i) values[i] = std::int16_t(values[i] + row[i]);
        }
    }
}

void apply(const Accumulator& src, Accumulator& dst, const Delta& delta) {
    for (int c = 0; c < 2; ++c) {
        const std::int16_t* from = src.values[c];
        std::int16_t* to = dst.values[c];
        const std::int16_t* add[4];
        const std::int16_t* sub[4];
        for (int k = 0; k < delta.adds; ++k)
            add[k] = network.feature_weights[feature(Color(c), delta.add_piece[k], delta.add_square[k])];
        for (int k = 0; k < delta.subs; ++k)
            sub[k] = network.feature_weights[feature(Color(c), delta.sub_piece[k], delta.sub_square[k])];
        // Cas courants en une seule passe : coup calme, prise.
        if (delta.adds == 1 && delta.subs == 1) {
            for (int i = 0; i < HIDDEN; ++i) to[i] = std::int16_t(from[i] + add[0][i] - sub[0][i]);
        } else if (delta.adds == 1 && delta.subs == 2) {
            for (int i = 0; i < HIDDEN; ++i) to[i] = std::int16_t(from[i] + add[0][i] - sub[0][i] - sub[1][i]);
        } else {
            std::memcpy(to, from, sizeof(std::int16_t) * HIDDEN);
            for (int k = 0; k < delta.adds; ++k)
                for (int i = 0; i < HIDDEN; ++i) to[i] = std::int16_t(to[i] + add[k][i]);
            for (int k = 0; k < delta.subs; ++k)
                for (int i = 0; i < HIDDEN; ++i) to[i] = std::int16_t(to[i] - sub[k][i]);
        }
    }
}

int evaluate(const Accumulator& acc, Color side_to_move) {
    const std::int16_t* us = acc.values[side_to_move];
    const std::int16_t* them = acc.values[~side_to_move];
    const std::int16_t* w = network.output_weights;
    std::int64_t sum = screlu_dot(us, w) + screlu_dot(them, w + HIDDEN);
    // Echelle QA * QA * QB -> QA * QB, puis biais, puis centipions. Division
    // entiere tronquee vers zero, comme l'export Python (tools/train_nnue768.py).
    sum = sum / QA + network.output_bias;
    return int(sum * SCALE / (std::int64_t(QA) * QB));
}

}  // namespace nnue
}  // namespace chess
