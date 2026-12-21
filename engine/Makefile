# Moteur C++ de Taudambot.
#
#   make            compile build/taudambot, build/perft, build/tool et build/datagen
#   make test       suite perft de reference (profondeur 5)
#   make pgo PGO_NET=<reseau>
#                   build/taudambot compile en deux passes, guide par le profil
#                   de `taudambot bench` (recherche identique, plus rapide)
#
# Sous Windows avec MinGW : mingw32-make (le compilateur doit etre dans le PATH,
# ex. C:\MinGW\bin). En production, le moteur est compile en 64 bits sous Linux.

CXX ?= g++
CXXFLAGS ?= -O3 -std=c++14 -Wall -Wextra -Wpedantic
BUILD := build

ifeq ($(OS),Windows_NT)
  EXE := .exe
  # Edition de liens statique : sinon l'executable cherche les DLL de MinGW
  # et plante (0xC000007B) quand un autre programme le lance hors de leur PATH.
  LDFLAGS += -static
endif

CORE := src/bitboard.cpp src/position.cpp src/movegen.cpp src/nnue.cpp
ENGINE := $(CORE) src/eval.cpp src/search.cpp
HEADERS := $(wildcard src/*.h)

all: $(BUILD)/taudambot$(EXE) $(BUILD)/perft$(EXE) $(BUILD)/tool$(EXE) $(BUILD)/datagen$(EXE)

# Le moteur UCI, lance par lichess-bot.
$(BUILD)/taudambot$(EXE): $(ENGINE) src/uci_main.cpp $(HEADERS)
	@mkdir -p $(BUILD) 2>/dev/null || mkdir $(BUILD)
	$(CXX) $(CXXFLAGS) -o $@ $(ENGINE) src/uci_main.cpp $(LDFLAGS)

$(BUILD)/perft$(EXE): $(CORE) src/perft_main.cpp $(HEADERS)
	@mkdir -p $(BUILD) 2>/dev/null || mkdir $(BUILD)
	$(CXX) $(CXXFLAGS) -o $@ $(CORE) src/perft_main.cpp $(LDFLAGS)

$(BUILD)/tool$(EXE): $(ENGINE) src/tool_main.cpp $(HEADERS)
	@mkdir -p $(BUILD) 2>/dev/null || mkdir $(BUILD)
	$(CXX) $(CXXFLAGS) -o $@ $(ENGINE) src/tool_main.cpp $(LDFLAGS)

# Generation de donnees pour le NNUE (parties du moteur contre lui-meme).
$(BUILD)/datagen$(EXE): $(ENGINE) src/datagen_main.cpp $(HEADERS)
	@mkdir -p $(BUILD) 2>/dev/null || mkdir $(BUILD)
	$(CXX) $(CXXFLAGS) -o $@ $(ENGINE) src/datagen_main.cpp $(LDFLAGS)

# Compilation guidee par profil (PGO) : une premiere passe instrumentee joue
# `taudambot bench`, la seconde se sert des compteurs (fichiers .gcda ranges a
# cote de l'executable). Le profil depend du reseau : PGO_NET doit etre celui
# de la production.
PGO_NET ?=
PGO_DEPTH ?= 13
.PHONY: pgo
pgo: $(ENGINE) src/uci_main.cpp $(HEADERS)
	@mkdir -p $(BUILD) 2>/dev/null || mkdir $(BUILD)
	rm -f $(BUILD)/taudambot$(EXE) $(BUILD)/taudambot*.gcda
	$(CXX) $(CXXFLAGS) -fprofile-generate -o $(BUILD)/taudambot$(EXE) $(ENGINE) src/uci_main.cpp $(LDFLAGS)
	./$(BUILD)/taudambot$(EXE) bench $(PGO_DEPTH) $(PGO_NET)
	rm -f $(BUILD)/taudambot$(EXE)
	$(CXX) $(CXXFLAGS) -fprofile-use -fprofile-correction -Wno-missed-profile -o $(BUILD)/taudambot$(EXE) $(ENGINE) src/uci_main.cpp $(LDFLAGS)
	rm -f $(BUILD)/taudambot*.gcda

.PHONY: all test clean
test: $(BUILD)/perft$(EXE)
	./$(BUILD)/perft$(EXE) suite 5

clean:
	rm -rf $(BUILD)
