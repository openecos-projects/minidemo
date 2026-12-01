#include "Vminidemo.h"
#include "verilated.h"
#include "verilated_vcd_c.h"
#include "../eval/soc_compare/sim/spi_flash_model.h"
#include <csignal>
#include <cctype>
#include <fcntl.h>
#include <memory>
#include <sstream>
#include <termios.h>
#include <unistd.h>

#ifndef UART_CLKS_PER_BIT
#define UART_CLKS_PER_BIT 432
#endif
static_assert(UART_CLKS_PER_BIT >= 16 && UART_CLKS_PER_BIT <= 16 * 65535 &&
              UART_CLKS_PER_BIT % 16 == 0, "Invalid UART divisor");
static volatile sig_atomic_t interrupted = 0;
static void stop(int) { interrupted = 1; }

class Terminal {
    int flags = -1;
    bool tty = false;
    termios original{};
public:
    explicit Terminal(bool enable) {
        if (!enable) return;
        flags = fcntl(STDIN_FILENO, F_GETFL);
        if (flags < 0 || fcntl(STDIN_FILENO, F_SETFL, flags | O_NONBLOCK) < 0)
            throw std::runtime_error("cannot configure stdin");
        tty = isatty(STDIN_FILENO);
        if (tty) {
            if (tcgetattr(STDIN_FILENO, &original)) throw std::runtime_error("tcgetattr");
            termios raw = original;
            raw.c_lflag &= ~(ICANON | ECHO);
            raw.c_iflag &= ~(ICRNL | IXON);
            raw.c_cc[VMIN] = 0;
            raw.c_cc[VTIME] = 0;
            if (tcsetattr(STDIN_FILENO, TCSANOW, &raw)) throw std::runtime_error("tcsetattr");
        }
    }
    ~Terminal() {
        if (tty) tcsetattr(STDIN_FILENO, TCSANOW, &original);
        if (flags >= 0) fcntl(STDIN_FILENO, F_SETFL, flags);
    }
};

class SerialInput {
    uint64_t offset = 0;
public:
    std::deque<uint16_t> bytes;
    int started = -1;
    void clear() { bytes.clear(); offset = 0; }
    bool tick() {
        started = -1;
        if (bytes.empty()) return true;
        if (!offset) started = bytes.front() & 255;
        unsigned bit = offset / UART_CLKS_PER_BIT;
        bool value = bit == 0 ? false : bit <= 8 ? (bytes.front() >> (bit - 1)) & 1
                     : bit == 9 ? !(bytes.front() & 256) : true;
        if (++offset == 12 * UART_CLKS_PER_BIT) { bytes.pop_front(); offset = 0; }
        return value;
    }
};

// Observe transmitted command bytes so a q or the exit text echoed by the
// firmware cannot end the terminal. The actual exit still requires UART TX.
class ConsoleExit {
    enum class Mode { Command, Echo, Page } mode = Mode::Command;
    bool requested = false;
    std::string tail;
public:
    void input(int byte) {
        if (byte < 0) return;
        if (mode == Mode::Echo) {
            if (byte == 27) mode = Mode::Command;
        } else if (mode == Mode::Page) {
            if (byte == 27 || std::isxdigit(static_cast<unsigned char>(byte)))
                mode = Mode::Command;
        } else if (byte == 'e' || byte == 'E') mode = Mode::Echo;
        else if (byte == 'd' || byte == 'D') mode = Mode::Page;
        else if (byte == 'q' || byte == 'Q') { requested = true; tail.clear(); }
    }
    bool output(char byte) {
        if (!requested) return false;
        static const std::string marker = "Console exited.\r\n";
        tail += byte;
        if (tail.size() > marker.size()) tail.erase(0, 1);
        return tail == marker;
    }
};

class SerialOutput {
    int stage = -1;
    unsigned remaining = 0;
    uint8_t byte = 0;
public:
    int tick(bool pin) {
        if (stage < 0) {
            if (!pin) { stage = 0; remaining = UART_CLKS_PER_BIT / 2; byte = 0; }
            return -1;
        }
        if (--remaining) return -1;
        if (stage == 0) {
            if (pin) throw std::runtime_error("UART invalid start bit");
        } else if (stage <= 8) {
            byte |= unsigned(pin) << (stage - 1);
        } else {
            if (!pin) throw std::runtime_error("UART invalid stop bit");
            stage = -1;
            return byte;
        }
        ++stage;
        remaining = UART_CLKS_PER_BIT;
        return -1;
    }
};

static std::vector<uint8_t> unhex(const std::string& s) {
    if (s.empty() || s.size() % 2) throw std::runtime_error("empty/odd script hex");
    std::vector<uint8_t> bytes;
    for (size_t i = 0; i < s.size(); i += 2) {
        for (size_t j = i; j < i + 2; ++j)
            if (!std::isxdigit(static_cast<unsigned char>(s[j])))
                throw std::runtime_error("invalid script hex");
        bytes.push_back(std::stoul(s.substr(i, 2), nullptr, 16));
    }
    return bytes;
}
struct Action { std::string type; std::vector<uint8_t> bytes; uint64_t cycles = 0; };
class Script {
    std::vector<Action> actions;
    size_t index = 0, offset = 0;
    uint64_t wait_end = 0;
public:
    uint64_t received = 0, sent = 0;
    explicit Script(const std::string& path) {
        if (path.empty()) return;
        std::ifstream input(path);
        if (!input) throw std::runtime_error("cannot open script: " + path);
        std::string line;
        while (std::getline(input, line)) {
            if (line.empty() || line[0] == '#') continue;
            std::istringstream row(line);
            std::string op, value, extra;
            row >> op;
            Action action; action.type = op;
            if (op == "expect" || op == "send" || op == "badstop") {
                row >> value;
                action.bytes = unhex(value);
            } else if (op == "wait") {
                if (!(row >> action.cycles) || !action.cycles)
                    throw std::runtime_error("invalid script wait");
            } else if (op != "reset") throw std::runtime_error("unknown script operation: " + op);
            if (row >> extra) throw std::runtime_error("extra script argument");
            actions.push_back(action);
        }
        if (actions.empty()) throw std::runtime_error("empty script");
    }
    bool advance(uint64_t cycle, SerialInput& input, uint64_t& reset_until) {
        while (index < actions.size()) {
            const auto& a = actions[index];
            if (a.type == "expect") return false;
            if (a.type == "send" || a.type == "badstop") {
                for (auto b : a.bytes) input.bytes.push_back(b | (a.type == "badstop" ? 256 : 0));
                sent += a.bytes.size();
            } else if (a.type == "wait") {
                if (!wait_end) wait_end = cycle + a.cycles;
                if (cycle < wait_end) return false;
                wait_end = 0;
            } else {
                reset_until = cycle + 16;
                input.clear();
            }
            ++index;
        }
        return input.bytes.empty();
    }
    void output(uint8_t byte) {
        ++received;
        if (index == actions.size() || actions[index].type != "expect")
            throw std::runtime_error("unexpected UART output outside expect");
        if (byte != actions[index].bytes[offset]) {
            std::ostringstream error;
            error << "UART mismatch at action " << index << " byte " << offset
                  << ": got " << unsigned(byte) << " expected " << unsigned(actions[index].bytes[offset]);
            throw std::runtime_error(error.str());
        }
        if (++offset == actions[index].bytes.size()) { ++index; offset = 0; }
    }
    size_t current_action() const { return index; }
};

int main(int argc, char** argv) {
    try {
        std::string flash_path = "build/console.bin", script_path, trace_path;
        uint64_t half_ps = 10000, max_cycles = 100000000, flash_delay = 5000;
        bool quiet = false;
        for (int i = 1; i < argc; ++i) {
            std::string arg = argv[i];
            if (arg == "--quiet") { quiet = true; continue; }
            if (arg == "--help") {
                std::cout << "Console simulator: --flash BIN --script FILE --trace VCD\n"
                             "  --half-period-ps N --max-cycles N --flash-tclqv-ps N --quiet\n"
                             "No script: interactive UART terminal; q/Q at prompt exits, Ctrl-] aborts.\n";
                return 0;
            }
            if (++i == argc) throw std::runtime_error("missing option value");
            std::string value = argv[i];
            if (arg == "--flash") flash_path = value;
            else if (arg == "--script") script_path = value;
            else if (arg == "--trace") trace_path = value;
            else if (arg == "--half-period-ps") half_ps = std::stoull(value);
            else if (arg == "--max-cycles") max_cycles = std::stoull(value);
            else if (arg == "--flash-tclqv-ps") flash_delay = std::stoull(value);
            else throw std::runtime_error("unknown option: " + arg);
        }
        if (!half_ps || !max_cycles) throw std::runtime_error("period/timeout must be positive");
        bool interactive = script_path.empty();
        Terminal terminal(interactive);
        std::signal(SIGINT, stop);
        std::signal(SIGTERM, stop);
        if (interactive) std::cerr << "Interactive UART: h/i/e/d/t/q; q quits, Ctrl-] aborts. Wait for prompts.\n";
        Script script(script_path);
        VerilatedContext context;
        context.commandArgs(argc, argv);
        context.traceEverOn(!trace_path.empty());
        Vminidemo dut{&context};
        std::unique_ptr<VerilatedVcdC> trace;
        if (!trace_path.empty()) {
            trace = std::make_unique<VerilatedVcdC>();
            dut.trace(trace.get(), 99); trace->open(trace_path.c_str());
            if (!trace->isOpen()) throw std::runtime_error("cannot open trace");
        }
        SpiFlash flash(flash_path);
        SerialInput input;
        SerialOutput output;
        ConsoleExit console_exit;
        uint64_t reset_until = 16, complete_cycle = 0, cycle = 0;
        uint64_t quit_cycle = 0;
        bool primed = false, passed = false;
        dut.reset = 1; dut.uart_rx = 1; dut.spi_miso = 1;
        for (; !context.gotFinish() && !interrupted && (interactive || cycle < max_cycles); ++cycle) {
            if (interactive && quit_cycle && cycle - quit_cycle > 12 * UART_CLKS_PER_BIT) {
                passed = true;
                break;
            }
            if (!interactive && script.advance(cycle, input, reset_until)) {
                if (!complete_cycle) complete_cycle = cycle;
                if (cycle - complete_cycle > 12 * UART_CLKS_PER_BIT) { passed = true; break; }
            }
            if (interactive && !quit_cycle && cycle % 1024 == 0) {
                unsigned char bytes[256];
                ssize_t n = read(STDIN_FILENO, bytes, sizeof(bytes));
                for (ssize_t i = 0; i < n; ++i) {
                    if (bytes[i] == 29) interrupted = 1;
                    else input.bytes.push_back(bytes[i]);
                }
            }
            dut.reset = cycle < reset_until;
            if (dut.reset) { output = SerialOutput{}; input.clear(); }
            flash.allow_reset_abort = dut.reset;
            dut.uart_rx = input.tick();
            if (interactive) console_exit.input(input.started);
            for (unsigned phase = 0; phase < 2; ++phase) {
                dut.clk = phase;
                if (primed) dut.spi_miso = flash.update(dut.spi_cs_n, dut.spi_sck, dut.spi_mosi,
                                                        context.time(), flash_delay, 108);
                dut.eval(); primed = true;
                dut.spi_miso = flash.update(dut.spi_cs_n, dut.spi_sck, dut.spi_mosi,
                                            context.time(), flash_delay, 108);
                dut.eval();
                if (trace) trace->dump(context.time());
                context.timeInc(half_ps);
            }
            if (dut.reset) continue;
            if (dut.fault) throw std::runtime_error("SoC bus fault");
            int byte = output.tick(dut.uart_tx);
            if (byte >= 0) {
                if (quit_cycle) throw std::runtime_error("UART output after console exit");
                if (!quiet) std::cout << char(byte) << std::flush;
                if (!interactive) script.output(byte);
                else if (console_exit.output(char(byte))) { quit_cycle = cycle; input.clear(); }
            }
        }
        dut.final();
        if (trace) trace->close();
        if (interactive && interrupted) return 0;
        if (interactive && passed) return 0;
        if (!passed) throw std::runtime_error("console timeout at action " + std::to_string(script.current_action()));
        if (!flash.reads || flash.first_address != 0) throw std::runtime_error("invalid Flash boot");
        std::cerr << "CONSOLE_PASS cycles=" << cycle << " tx=" << script.received
                  << " rx=" << script.sent << " flash_words=" << flash.reads << '\n';
        return 0;
    } catch (const std::exception& e) {
        std::cerr << "\nFAIL: " << e.what() << '\n';
        return 1;
    }
}
