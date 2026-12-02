# Moteur C++ de Taudambot.
#
#   make            compile build/perft et build/tool
#   make test       suite perft de reference (profondeur 5)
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

CORE := src/bitboard.cpp src/position.cpp src/movegen.cpp
ENGINE := $(CORE) src/eval.cpp src/search.cpp
HEADERS := $(wildcard src/*.h)

all: $(BUILD)/taudambot$(EXE) $(BUILD)/perft$(EXE) $(BUILD)/tool$(EXE)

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

.PHONY: all test clean
test: $(BUILD)/perft$(EXE)
	./$(BUILD)/perft$(EXE) suite 5

clean:
	rm -rf $(BUILD)
