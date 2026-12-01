#pragma once
#include <algorithm>
#include <cstdint>
#include <deque>
#include <fstream>
#include <iostream>
#include <iterator>
#include <stdexcept>
#include <string>
#include <vector>

// External flash model. It only observes CS/SCK/MOSI and drives MISO;
// there is no access to CPU registers or internal memory buses.
class SpiFlash {
    std::vector<uint8_t> memory;
    bool old_cs = true, old_sck = false;
    uint32_t header = 0, address = 0;
    unsigned edges = 0;
    unsigned data_start = 32;
    bool miso = true;
    uint64_t last_sck_edge_ps = 0;
    uint64_t cs_high_since_ps = 0;
    bool have_sck_edge = false;
    bool have_cs_high_since = false;
    bool old_mosi = false, have_rise = false;
    uint64_t last_mosi_change_ps = 0, last_rise_ps = 0, cs_fall_ps = 0;
    uint64_t active_max_sck_mhz = 108;
    std::deque<std::pair<uint64_t, bool>> pending_miso;
public:
    // Only an externally requested controller reset may abort a partial read.
    // All SCK, CS, MOSI and normal-transfer completeness checks remain active.
    bool allow_reset_abort = false;
    uint64_t reads = 0;
    uint64_t commands = 0;
    uint32_t first_address = 0;
    std::vector<uint32_t> command_addresses;

    explicit SpiFlash(const std::string& path) : memory(1u << 24, 0xff) {
        std::ifstream input(path, std::ios::binary);
        if (!input) throw std::runtime_error("cannot open flash image: " + path);
        std::vector<uint8_t> bytes((std::istreambuf_iterator<char>(input)), {});
        if (bytes.empty() || bytes.size() > memory.size())
            throw std::runtime_error("flash image must contain 1..16777216 bytes");
        std::copy(bytes.begin(), bytes.end(), memory.begin());
        std::cerr << "Flash image: " << path << " (" << bytes.size() << " bytes)\n";
    }

    bool update(bool cs, bool sck, bool mosi, uint64_t now_ps,
                uint64_t tclqv_ps, uint64_t max_sck_mhz) {
        while (!pending_miso.empty() && pending_miso.front().first <= now_ps) {
            miso = pending_miso.front().second;
            pending_miso.pop_front();
        }
        if (old_cs && !cs) {
            if (sck) throw std::runtime_error("SPI mode 0 requires idle SCK=0");
            if (have_cs_high_since && now_ps - cs_high_since_ps < 20000)
                throw std::runtime_error("SPI CS high time is shorter than N25Q tSHSL=20 ns");
            header = 0;
            edges = 0;
            data_start = 32;
            cs_fall_ps = now_ps;
            pending_miso.clear();
        }
        if (mosi != old_mosi) {
            if (!old_cs && !cs && have_rise && edges <= 32 &&
                now_ps - last_rise_ps < 3000)
                throw std::runtime_error("SPI MOSI hold violates N25Q tCHDX=3 ns");
            last_mosi_change_ps = now_ps;
        }
        if (!old_cs && cs) {
            if (have_rise && now_ps - last_rise_ps < 4000)
                throw std::runtime_error("SPI CS hold violates N25Q tCHSH=4 ns");
            if (!allow_reset_abort && (edges < data_start + 32 || ((edges - data_start) % 32) != 0))
                throw std::runtime_error("incomplete SPI flash read: edges=" +
                    std::to_string(edges) + " data_start=" + std::to_string(data_start));
            miso = true;
            cs_high_since_ps = now_ps;
            have_cs_high_since = true;
            pending_miso.clear();
        }
        if (sck != old_sck) {
            if (have_sck_edge && now_ps > last_sck_edge_ps && max_sck_mhz) {
                const uint64_t limit_mhz = active_max_sck_mhz < max_sck_mhz
                    ? active_max_sck_mhz : max_sck_mhz;
                const uint64_t min_half_period_ps = (500000 + limit_mhz - 1) / limit_mhz;
                if (now_ps - last_sck_edge_ps < min_half_period_ps)
                    throw std::runtime_error("SPI SCK exceeds N25Q READ frequency limit");
            }
            last_sck_edge_ps = now_ps;
            have_sck_edge = true;
        }
        if (!cs && !old_sck && sck) {
            if (edges == 0 && now_ps - cs_fall_ps < 4000)
                throw std::runtime_error("SPI CS setup violates N25Q tSLCH=4 ns");
            if (edges < 32 && now_ps - last_mosi_change_ps < 1750)
                throw std::runtime_error("SPI MOSI setup violates N25Q tDVCH=1.75 ns");
            last_rise_ps = now_ps;
            have_rise = true;
            if (edges < 32) {
                header = (header << 1) | unsigned(mosi);
                if (edges == 31) {
                    const unsigned opcode = header >> 24;
                    if (opcode != 0x03 && opcode != 0x0b)
                        throw std::runtime_error("flash expected READ (0x03) or FAST READ (0x0b)");
                    data_start = opcode == 0x0b ? 40 : 32;
                    active_max_sck_mhz = opcode == 0x0b ? 108 : 54;
                    ++commands;
                    address = header & 0xffffff;
                    command_addresses.push_back(address);
                    if (reads == 0) first_address = address;
                    if ((address & 3) != 0)
                        throw std::runtime_error("unaligned SPI word address");
                }
            }
            if (edges >= data_start && ((edges - data_start) % 32) == 31)
                ++reads;
            ++edges;
        }
        if (!cs && old_sck && !sck && edges >= data_start) {
            const unsigned bit = edges - data_start;
            const bool next_miso =
                (memory.at((address + bit / 8) & 0xffffff) >> (7 - bit % 8)) & 1;
            pending_miso.emplace_back(now_ps + tclqv_ps, next_miso);
        }
        old_cs = cs;
        old_sck = sck;
        old_mosi = mosi;
        return miso;
    }
};

