#pragma once
#include "processor.h"
#include "simif.h"
#include <cstdint>
#include <map>
#include <vector>
constexpr uint32_t BASE=0x80000000u;
constexpr size_t MEM_SIZE=256*1024;
struct Reference: simif_t {
    cfg_t config;
    std::vector<uint8_t> memory;
    std::map<size_t,processor_t*> harts;
    Reference(): memory(MEM_SIZE) {
        config.isa="RV32IMC_Zicsr_Zifencei";config.priv="M";
        config.pmpregions=0;config.hartids={0};
        config.mem_layout={mem_cfg_t(BASE,MEM_SIZE)};
    }
    char* addr_to_mem(reg_t address) override {
        if(address>=BASE && address<BASE+MEM_SIZE) return reinterpret_cast<char*>(memory.data()+address-BASE);
        return nullptr;
    }
    bool mmio_load(reg_t,size_t,uint8_t*) override {return false;}
    bool mmio_store(reg_t,size_t,const uint8_t*) override {return false;}
    void proc_reset(unsigned) override {}
    const cfg_t& get_cfg() const override {return config;}
    const std::map<size_t,processor_t*>& get_harts() const override {return harts;}
    const char* get_symbol(uint64_t) override {return nullptr;}
};
