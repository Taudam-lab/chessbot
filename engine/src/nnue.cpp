#include "nnue.h"

#include <algorithm>
#include <cstdio>
#include <cstring>
#include <vector>

#if defined(__AVX2__) || defined(__SSE4_1__)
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

// Tableau aligne sur une ligne de cache : une lecture de 32 octets a cheval sur
// deux lignes compte double.
template <class T>
class Aligned {
public:
    // Deplacable mais pas copiable : une copie n'aurait pas le meme decalage.
    Aligned() = default;
    Aligned(Aligned&&) = default;
    Aligned& operator=(Aligned&&) = default;
    void resize(std::size_t n) {
        bytes_.assign(n * sizeof(T) + 63, 0);
        size_ = n;
    }
    T* data() { return reinterpret_cast<T*>((reinterpret_cast<std::uintptr_t>(bytes_.data()) + 63) & ~std::uintptr_t(63)); }
    const T* data() const { return const_cast<Aligned*>(this)->data(); }
    std::size_t size() const { return size_; }
    T& operator[](std::size_t i) { return data()[i]; }

private:
    std::vector<char> bytes_;
    std::size_t size_ = 0;
};

struct Network {
    int hidden = 0;
    int buckets = 1;
    Aligned<std::int16_t> feature_weights;      // [INPUTS][hidden]
    std::vector<std::int16_t> feature_bias;     // [hidden]
    std::vector<std::int16_t> output_weights;   // [buckets][2 * hidden]
    std::vector<std::int32_t> output_bias;      // [buckets]
    // Variante a couches, poids ranges pour le calcul vectoriel (ordre des
    // groupes, des paires et des sorties : voir `slot`).
    bool layered = false;
    Aligned<std::int8_t> w1;       // [buckets][hidden / 4][L2][4], puis un groupe nul
    Aligned<std::int32_t> b1;      // [buckets][L2]
    Aligned<std::int16_t> w2;      // [buckets][L2][L3][2] : entrees par paires
    Aligned<std::int32_t> b2;      // [buckets][L3]
    Aligned<std::int16_t> w3;      // [buckets][L3]
    std::vector<std::int32_t> b3;  // [buckets]
    // Groupes de 4 entrees dont les produits s'additionnent deux a deux en 16
    // bits (presque tous) : un bit par groupe ; les autres sont en liste.
    std::vector<std::uint8_t> narrow;              // [buckets][hidden / 32]
    std::vector<std::vector<std::uint16_t>> wide;  // [buckets]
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

// Place en memoire du bloc n° `block` (groupe de 4 entrees, paire de neurones).
// Les instructions `pack` d'AVX2 rangent 8 blocs dans l'ordre 0 1 4 5 2 3 6 7 : on
// range les poids de la meme facon plutot que de remettre les valeurs en ordre.
inline int slot(int block) {
#if defined(__AVX2__)
    constexpr int PACKED[8] = {0, 1, 4, 5, 2, 3, 6, 7};
    return block / 8 * 8 + PACKED[block % 8];
#else
    return block;
#endif
}

#if defined(__AVX2__) || defined(__SSE4_1__)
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

#if defined(__AVX2__)
inline __m256i load(const void* p) { return _mm256_loadu_si256(static_cast<const __m256i*>(p)); }

// clamp(a, 0, QA) * clamp(b, 0, QA) >> 9 pour 16 neurones a et leurs voisins b,
// H / 2 plus loin (255 * 255 / 512 = 127). Un b negatif donne un resultat
// negatif, que `packus` met a 0 ensuite.
template <int H>
inline __m256i products(const std::int16_t* values) {
    const __m256i qa = _mm256_set1_epi16(QA);
    const __m256i a = _mm256_min_epi16(_mm256_max_epi16(load(values), _mm256_setzero_si256()), qa);
    const __m256i b = _mm256_min_epi16(load(values + H / 2), qa);
    return _mm256_mulhi_epi16(_mm256_slli_epi16(a, 7), b);
}

template <int H>
int evaluate_layers(const Accumulator& acc, Color side_to_move, int bucket) {
    static_assert(H % 64 == 0, "taille de couche cachee non geree");
    constexpr int GROUPS = H / 4;
    const std::int8_t* w1 = network.w1.data() + std::size_t(bucket) * H * L2;
    const std::int32_t* b1 = network.b1.data() + bucket * L2;
    const std::int16_t* w2 = network.w2.data() + bucket * 2 * L2 * L3;
    const std::int32_t* b2 = network.b2.data() + bucket * L3;
    const std::int16_t* w3 = network.w3.data() + bucket * L3;
    const std::uint8_t* narrow = network.narrow.data() + bucket * (GROUPS / 8);
    const __m256i zero = _mm256_setzero_si256(), ones = _mm256_set1_epi16(1), unit = _mm256_set1_epi32(UNIT);

    // Entrees, et liste des groupes de 4 non nuls : on ne multiplie que ceux-la.
    alignas(32) std::uint8_t in[H + 32];
    _mm256_store_si256(reinterpret_cast<__m256i*>(in + H), zero);
    std::uint16_t groups[GROUPS + 8];
    int count = 0;
    for (int at = 0; at < H; at += 32) {
        const std::int16_t* values =
            at < H / 2 ? acc.values[side_to_move] + at : acc.values[~side_to_move] + at - H / 2;
        const __m256i bytes = _mm256_packus_epi16(products<H>(values), products<H>(values + 16));
        _mm256_store_si256(reinterpret_cast<__m256i*>(in + at), bytes);
        const unsigned mask =
            unsigned(_mm256_movemask_ps(_mm256_castsi256_ps(_mm256_cmpgt_epi32(bytes, zero)))) & narrow[at / 32];
        _mm_storeu_si128(reinterpret_cast<__m128i*>(groups + count),
                         _mm_add_epi16(_mm_set1_epi16(short(at / 4)),
                                       _mm_loadu_si128(reinterpret_cast<const __m128i*>(BITS.positions[mask]))));
        count += popcount(mask);
    }

    // 16 neurones. 2 * 127 * 127 < 2^15 : maddubs ne sature pas.
    const auto group = [&](int g) {
        std::int32_t four;
        std::memcpy(&four, in + 4 * g, 4);
        return _mm256_set1_epi32(four);
    };
    __m256i s0 = load(b1), s1 = load(b1 + 8);
    groups[count] = GROUPS;  // groupe nul, si leur nombre est impair
    for (int k = 0; k < count; k += 2) {
        const __m256i x = group(groups[k]), y = group(groups[k + 1]);
        const std::int8_t *wx = w1 + groups[k] * 4 * L2, *wy = w1 + groups[k + 1] * 4 * L2;
        const __m256i p0 = _mm256_add_epi16(_mm256_maddubs_epi16(x, load(wx)), _mm256_maddubs_epi16(y, load(wy)));
        const __m256i p1 =
            _mm256_add_epi16(_mm256_maddubs_epi16(x, load(wx + 32)), _mm256_maddubs_epi16(y, load(wy + 32)));
        s0 = _mm256_add_epi32(s0, _mm256_madd_epi16(p0, ones));
        s1 = _mm256_add_epi32(s1, _mm256_madd_epi16(p1, ones));
    }
    for (const int g : network.wide[bucket]) {
        const __m256i x = group(g);
        s0 = _mm256_add_epi32(s0, _mm256_madd_epi16(_mm256_maddubs_epi16(x, load(w1 + g * 4 * L2)), ones));
        s1 = _mm256_add_epi32(s1, _mm256_madd_epi16(_mm256_maddubs_epi16(x, load(w1 + g * 4 * L2 + 32)), ones));
    }

    // 32 activations int16, lues deux par deux.
    const auto linear = [&](__m256i s) { return _mm256_min_epi32(_mm256_max_epi32(s, zero), unit); };
    const auto square = [&](__m256i s) {
        s = _mm256_min_epi32(_mm256_abs_epi32(s), unit);
        return _mm256_srli_epi32(_mm256_mullo_epi32(s, s), 13);
    };
    alignas(32) std::int32_t pairs[L2];
    _mm256_store_si256(reinterpret_cast<__m256i*>(pairs), _mm256_packs_epi32(linear(s0), linear(s1)));
    _mm256_store_si256(reinterpret_cast<__m256i*>(pairs + 8), _mm256_packs_epi32(square(s0), square(s1)));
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
    const __m256i sums =
        _mm256_add_epi32(_mm256_madd_epi16(_mm256_packs_epi32(rescale(h0), rescale(h1)), load(w3)),
                         _mm256_madd_epi16(_mm256_packs_epi32(rescale(h2), rescale(h3)), load(w3 + 16)));
    std::int32_t lanes[8];
    _mm256_storeu_si256(reinterpret_cast<__m256i*>(lanes), sums);
    std::int64_t total = network.b3[bucket];
    for (std::int32_t lane : lanes) total += lane;
    return int(total * SCALE / (std::int64_t(UNIT) * Q2));
}
#elif defined(__SSE4_1__)
// Meme calcul que la version AVX2 ci-dessus (voir ses commentaires), avec des
// registres de 128 bits, pour les processeurs d'avant 2013. Ici, `pack` garde l'ordre.
inline __m128i load(const void* p) { return _mm_loadu_si128(static_cast<const __m128i*>(p)); }

template <int H>
inline __m128i products(const std::int16_t* values) {
    const __m128i qa = _mm_set1_epi16(QA);
    const __m128i a = _mm_min_epi16(_mm_max_epi16(load(values), _mm_setzero_si128()), qa);
    const __m128i b = _mm_min_epi16(load(values + H / 2), qa);
    return _mm_mulhi_epi16(_mm_slli_epi16(a, 7), b);
}

template <int H>
int evaluate_layers(const Accumulator& acc, Color side_to_move, int bucket) {
    static_assert(H % 64 == 0, "taille de couche cachee non geree");
    constexpr int GROUPS = H / 4;
    constexpr int R1 = L2 / 4, R2 = L3 / 4;  // registres par couche
    const std::int8_t* w1 = network.w1.data() + std::size_t(bucket) * H * L2;
    const std::int32_t* b1 = network.b1.data() + bucket * L2;
    const std::int16_t* w2 = network.w2.data() + bucket * 2 * L2 * L3;
    const std::int32_t* b2 = network.b2.data() + bucket * L3;
    const std::int16_t* w3 = network.w3.data() + bucket * L3;
    const std::uint8_t* narrow = network.narrow.data() + bucket * (GROUPS / 8);
    const __m128i zero = _mm_setzero_si128(), ones = _mm_set1_epi16(1), unit = _mm_set1_epi32(UNIT);

    alignas(16) std::uint8_t in[H + 16];
    _mm_store_si128(reinterpret_cast<__m128i*>(in + H), zero);
    std::uint16_t groups[GROUPS + 8];
    int count = 0;
    for (int at = 0; at < H; at += 16) {
        const std::int16_t* values =
            at < H / 2 ? acc.values[side_to_move] + at : acc.values[~side_to_move] + at - H / 2;
        const __m128i bytes = _mm_packus_epi16(products<H>(values), products<H>(values + 8));
        _mm_store_si128(reinterpret_cast<__m128i*>(in + at), bytes);
        const unsigned mask = unsigned(_mm_movemask_ps(_mm_castsi128_ps(_mm_cmpgt_epi32(bytes, zero)))) &
                              (narrow[at / 32] >> (at % 32 / 4));
        _mm_storeu_si128(reinterpret_cast<__m128i*>(groups + count),
                         _mm_add_epi16(_mm_set1_epi16(short(at / 4)), load(BITS.positions[mask])));
        count += popcount(mask);
    }

    const auto group = [&](int g) {
        std::int32_t four;
        std::memcpy(&four, in + 4 * g, 4);
        return _mm_set1_epi32(four);
    };
    __m128i s[R1];
    for (int r = 0; r < R1; ++r) s[r] = load(b1 + 4 * r);
    groups[count] = GROUPS;  // groupe nul, si leur nombre est impair
    for (int k = 0; k < count; k += 2) {
        const __m128i x = group(groups[k]), y = group(groups[k + 1]);
        const std::int8_t *wx = w1 + groups[k] * 4 * L2, *wy = w1 + groups[k + 1] * 4 * L2;
        for (int r = 0; r < R1; ++r) {
            const __m128i p =
                _mm_add_epi16(_mm_maddubs_epi16(x, load(wx + 16 * r)), _mm_maddubs_epi16(y, load(wy + 16 * r)));
            s[r] = _mm_add_epi32(s[r], _mm_madd_epi16(p, ones));
        }
    }
    for (const int g : network.wide[bucket]) {
        const __m128i x = group(g);
        for (int r = 0; r < R1; ++r)
            s[r] = _mm_add_epi32(s[r], _mm_madd_epi16(_mm_maddubs_epi16(x, load(w1 + g * 4 * L2 + 16 * r)), ones));
    }

    const auto linear = [&](__m128i v) { return _mm_min_epi32(_mm_max_epi32(v, zero), unit); };
    const auto square = [&](__m128i v) {
        v = _mm_min_epi32(_mm_abs_epi32(v), unit);
        return _mm_srli_epi32(_mm_mullo_epi32(v, v), 13);
    };
    alignas(16) std::int32_t pairs[L2];
    for (int r = 0; r < R1; r += 2) {
        _mm_store_si128(reinterpret_cast<__m128i*>(pairs + 2 * r), _mm_packs_epi32(linear(s[r]), linear(s[r + 1])));
        _mm_store_si128(reinterpret_cast<__m128i*>(pairs + L2 / 2 + 2 * r),
                        _mm_packs_epi32(square(s[r]), square(s[r + 1])));
    }
    __m128i h[R2];
    for (int r = 0; r < R2; ++r) h[r] = load(b2 + 4 * r);
    for (int i = 0; i < L2; ++i) {
        const __m128i x = _mm_set1_epi32(pairs[i]);
        const std::int16_t* w = w2 + i * 2 * L3;
        for (int r = 0; r < R2; ++r) h[r] = _mm_add_epi32(h[r], _mm_madd_epi16(x, load(w + 8 * r)));
    }
    const __m128i top = _mm_set1_epi32(UNIT * Q2);
    const auto rescale = [&](__m128i v) { return _mm_srai_epi32(_mm_min_epi32(_mm_max_epi32(v, zero), top), 9); };
    __m128i sums = zero;
    for (int r = 0; r < R2; r += 2)
        sums = _mm_add_epi32(sums, _mm_madd_epi16(_mm_packs_epi32(rescale(h[r]), rescale(h[r + 1])), load(w3 + 4 * r)));
    std::int32_t lanes[4];
    _mm_storeu_si128(reinterpret_cast<__m128i*>(lanes), sums);
    std::int64_t total = network.b3[bucket];
    for (std::int32_t lane : lanes) total += lane;
    return int(total * SCALE / (std::int64_t(UNIT) * Q2));
}
#else
template <int H>
int evaluate_layers(const Accumulator& acc, Color side_to_move, int bucket) {
    const std::int8_t* w1 = network.w1.data() + std::size_t(bucket) * H * L2;
    const std::int32_t* b1 = network.b1.data() + bucket * L2;
    const std::int16_t* w2 = network.w2.data() + bucket * 2 * L2 * L3;
    const std::int32_t* b2 = network.b2.data() + bucket * L3;
    const std::int16_t* w3 = network.w3.data() + bucket * L3;
    const auto clamp = [](int v) { return v < 0 ? 0 : v > QA ? QA : v; };
    std::uint8_t in[H];
    for (int i = 0; i < H; ++i) {
        const std::int16_t* v = i < H / 2 ? acc.values[side_to_move] + i : acc.values[~side_to_move] + i - H / 2;
        in[i] = std::uint8_t(clamp(v[0]) * clamp(v[H / 2]) >> 9);
    }
    std::int32_t mid[2 * L2];
    for (int o = 0; o < L2; ++o) {
        std::int32_t sum = b1[o];
        for (int i = 0; i < H; ++i) sum += in[i] * w1[i / 4 * 4 * L2 + 4 * o + i % 4];
        const std::int32_t size = sum < -UNIT || sum > UNIT ? UNIT : sum < 0 ? -sum : sum;
        mid[o] = sum < 0 ? 0 : size;
        mid[L2 + o] = size * size >> 13;
    }
    std::int64_t total = network.b3[bucket];
    for (int o = 0; o < L3; ++o) {
        std::int32_t sum = b2[o];
        for (int i = 0; i < 2 * L2; ++i) sum += mid[i] * w2[i / 2 * 2 * L3 + 2 * o + i % 2];
        sum = sum < 0 ? 0 : sum > UNIT * Q2 ? UNIT * Q2 : sum;
        total += std::int64_t(sum >> 9) * w3[o];
    }
    return int(total * SCALE / (std::int64_t(UNIT) * Q2));
}
#endif

// Octets d'un reseau restant a lire.
struct Reader {
    const unsigned char* data;
    std::size_t left;
};

template <typename T>
bool read_array(Reader& in, T* data, std::size_t count) {
    const std::size_t bytes = count * sizeof(T);
    if (in.left < bytes) return false;
    std::memcpy(data, in.data, bytes);
    in.data += bytes;
    in.left -= bytes;
    return true;
}

// Petites couches d'un fichier de version 4, reordonnees pour le calcul.
bool read_layers(Reader& in, Network& net) {
    const int H = net.hidden, B = net.buckets;
    std::vector<std::int8_t> w1(std::size_t(B) * L2 * H);
    std::vector<std::int16_t> w2(std::size_t(B) * L3 * 2 * L2), w3(std::size_t(B) * L3);
    net.w1.resize(w1.size() + 4 * L2);
    net.b1.resize(B * L2);
    net.w2.resize(w2.size());
    net.b2.resize(B * L3);
    net.w3.resize(w3.size());
    net.b3.resize(B);
    if (!read_array(in, w1.data(), w1.size()) || !read_array(in, net.b1.data(), net.b1.size()) ||
        !read_array(in, w2.data(), w2.size()) || !read_array(in, net.b2.data(), net.b2.size()) ||
        !read_array(in, w3.data(), w3.size()) || !read_array(in, net.b3.data(), net.b3.size()))
        return false;
    net.narrow.assign(std::size_t(B) * (H / 32), 0);
    net.wide.assign(B, {});
    for (int b = 0; b < B; ++b) {
        for (int g = 0; g < H / 4; ++g) {
            const int place = slot(g);
            // Un produit maddubs (deux entrees) vaut au plus 127 fois la somme
            // des poids de meme signe : sous 129, deux produits tiennent sur 16 bits.
            int largest = 0;
            for (int o = 0; o < L2; ++o) {
                const std::int8_t* from = &w1[(std::size_t(b) * L2 + o) * H + 4 * g];
                std::copy(from, from + 4, &net.w1[(std::size_t(b) * H + 4 * place) * L2 + 4 * o]);
                for (int i = 0; i < 4; i += 2) {
                    const int x = from[i], y = from[i + 1];
                    largest = std::max({largest, std::max(x, 0) + std::max(y, 0), -std::min(x, 0) - std::min(y, 0)});
                }
            }
            if (2 * 127 * largest <= 32767) net.narrow[std::size_t(b) * (H / 32) + place / 8] |= std::uint8_t(1 << place % 8);
            else net.wide[b].push_back(std::uint16_t(place));
        }
        for (int o = 0; o < L3; ++o) {
            for (int i = 0; i < 2 * L2; ++i)
                net.w2[(b * L2 + slot(i / 2)) * 2 * L3 + 2 * o + i % 2] = w2[(b * L3 + o) * 2 * L2 + i];
            net.w3[b * L3 + 2 * slot(o / 2) + o % 2] = w3[b * L3 + o];
        }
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
    std::vector<unsigned char> bytes;
    unsigned char block[1 << 16];
    for (std::size_t n; (n = std::fread(block, 1, sizeof block, f)) > 0;) bytes.insert(bytes.end(), block, block + n);
    std::fclose(f);
    return load(bytes.data(), bytes.size(), error);
}

bool load(const unsigned char* data, std::size_t size, std::string& error) {
    Reader in{data, size};
    // Lecture dans une copie : un reseau tronque ne doit pas abimer celui qui
    // est deja charge.
    Network net;
    char magic[4];
    std::uint32_t header[3];
    std::uint32_t buckets = 1;
    std::uint32_t layers[2] = {L2, L3};
    bool ok = read_array(in, magic, 4) && read_array(in, header, 3);
    if (ok && header[0] >= 2) ok = read_array(in, &buckets, 1);
    if (ok && header[0] == 4) ok = read_array(in, layers, 2);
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
        ok = read_array(in, net.feature_weights.data(), net.feature_weights.size()) &&
             read_array(in, net.feature_bias.data(), net.feature_bias.size());
        if (ok && header[0] == 4) {
            ok = read_layers(in, net);
        } else if (ok) {
            net.output_weights.resize(2 * std::size_t(net.hidden) * net.buckets);
            net.output_bias.resize(net.buckets);
            ok = read_array(in, net.output_weights.data(), net.output_weights.size()) &&
                 read_array(in, net.output_bias.data(), net.output_bias.size());
        }
        if (in.left != 0) ok = false;
        if (!ok) error = "taille de fichier inattendue";
    } else {
        error = "en-tete illisible";
    }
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
