// Copie un reseau NNUE dans l'executable (voir EMBED_NET dans le Makefile).
//
// Un fichier assembleur a part plutot qu'un `asm` dans le C++ : les symboles
// d'un `asm` global peuvent se perdre a l'edition de liens avec -flto.
#define CONCAT_(a, b) a##b
#define CONCAT(a, b) CONCAT_(a, b)
// Windows 32 bits prefixe les noms du C par « _ », pas Linux.
#define SYMBOL(name) CONCAT(__USER_LABEL_PREFIX__, name)

#if defined(__ELF__)
    .section .rodata
#else
    .section .rdata,"dr"
#endif
    .globl SYMBOL(taudambot_embedded_net)
    .globl SYMBOL(taudambot_embedded_net_end)
    .balign 16
SYMBOL(taudambot_embedded_net):
    .incbin EMBED_NET_FILE
SYMBOL(taudambot_embedded_net_end):
    .byte 0

#if defined(__ELF__)
    // Sans cette section, l'editeur de liens rend la pile executable.
    .section .note.GNU-stack,"",%progbits
#endif
