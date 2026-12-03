#include "Vi2c_test_top.h"
#include "verilated.h"
#include "i2c_bus.h"
#include <cstdio>
#include <random>

struct Test {
    VerilatedContext context;
    Vi2c_test_top dut{&context};
    I2cBus bus;
    uint64_t cycles=0,half=4000;
    unsigned transfers=0,resets=0;
    bool raw=false;
    Test() {dut.clk=0;dut.resetn=0;dut.psel=0;dut.penable=0;dut.pwrite=0;dut.paddr=0;dut.pwdata=0;dut.pstrb=15;dut.pprot=0;}
    void settle() {
        dut.eval();
        if(!raw) {
            bus.update(context.time(),dut.scl_release,dut.sda_release,!dut.resetn);
            dut.scl_i=bus.scl;dut.sda_i=bus.sda;dut.eval();
        }
        if(dut.resetn && (dut.scl_o || dut.sda_o))throw std::runtime_error("I2C must never drive a logic one");
    }
    void tick(unsigned n=1) {
        while(n--) {dut.clk=0;settle();context.timeInc(half);dut.clk=1;settle();context.timeInc(half);++cycles;}
    }
    void reset() {
        dut.psel=0;dut.penable=0;dut.resetn=0;tick(4);dut.resetn=1;tick(12);++resets;
    }
    uint32_t access(bool wr,unsigned addr,uint32_t value=0,unsigned strobes=15) {
        dut.psel=1;dut.penable=0;dut.pwrite=wr;dut.paddr=addr;dut.pwdata=value;dut.pstrb=strobes;tick();
        dut.penable=1;dut.clk=0;settle();
        if(!dut.pready || dut.pslverr)throw std::runtime_error("APB response mismatch");
        auto result=dut.prdata;tick();dut.psel=0;dut.penable=0;tick();++transfers;return result;
    }
    void wr(unsigned a,uint32_t v,unsigned st=15){access(true,a,v,st);}
    uint32_t rd(unsigned a){return access(false,a);}
    static void expect(bool ok,const char* msg){if(!ok)throw std::runtime_error(msg);}
    void configure(unsigned divisor) {wr(0,0);wr(4,divisor);wr(0,0xc0);tick((divisor+1)*4+20);}
    uint32_t command(unsigned value) {
        wr(16,value);unsigned n=0;uint32_t status;
        do {status=rd(20);if(++n>1500000)throw std::runtime_error("I2C command timeout");}while(!(status&1) || (status&2));
        expect(!(status&2),"TIP did not clear");expect(!(status&32),"unexpected arbitration lost");
        tick(3);expect(dut.irq,"completion IRQ missing");wr(16,1);tick(3);expect(!dut.irq,"IRQ acknowledgement failed");
        return status;
    }
    void send(uint8_t value,bool start=false,bool stop=false,bool nack=false) {
        wr(8,value);auto status=command(16|(start?128:0)|(stop?64:0));
        expect(bool(status&128)==nack,"ACK/NACK result mismatch");
    }
    uint8_t read(bool nack,bool stop) {command(32|(nack?8:0)|(stop?64:0));return rd(12);}
    void stop(){command(64);tick(20);expect(!(rd(20)&64),"BUSY did not clear");}
    void transaction(unsigned div,unsigned length,unsigned seed) {
        reset();configure(div);
        bus.observed_low=bus.observed_high=bus.observed_period=UINT64_MAX;bus.previous_rise=0;
        if(div>=249){bus.min_low_ps=4700000;bus.min_high_ps=4000000;bus.min_data_setup_ps=250000;}
        else if(div>=62){bus.min_low_ps=1300000;bus.min_high_ps=600000;bus.min_data_setup_ps=100000;}
        else if(div>=24){bus.min_low_ps=500000;bus.min_high_ps=260000;bus.min_data_setup_ps=50000;}
        else {bus.min_low_ps=bus.min_high_ps=bus.min_data_setup_ps=0;}
        std::mt19937 rng(seed);std::vector<uint8_t> expected;
        send(0xa0,true);send(0x31);
        for(unsigned i=0;i<length;++i){uint8_t v=length==256?uint8_t(i*17+seed):uint8_t(rng());expected.push_back(v);send(v,false,i+1==length);}
        tick((div+1)*4+20);
        for(unsigned i=0;i<length;++i)expect(bus.memory[uint8_t(0x31+i)]==expected[i],"target memory scoreboard mismatch");
        send(0xa0,true);send(0x31);send(0xa1,true);
        for(unsigned i=0;i<length;++i)expect(read(i+1==length,i+1==length)==expected[i],"read scoreboard mismatch");
        tick((div+1)*4+20);expect(!bus.active,"missing STOP");
        expect(bus.restarts>0,"repeated START not exercised");
        std::printf("I2C_TIMING divisor=%u pclk_mhz=125 rise_ps=%llu min_low_ps=%llu min_high_ps=%llu min_period_ps=%llu\n",div,
            (unsigned long long)bus.rise_ps,(unsigned long long)bus.observed_low,(unsigned long long)bus.observed_high,
            (unsigned long long)bus.observed_period);
    }
    void glitch_filter() {
        reset();configure(62);bus.timing=false;
        for(unsigned phase=0;phase<32;++phase) {
            tick(phase+1);bus.external_sda_low=true;tick(5);bus.external_sda_low=false;tick(45);
            expect(!(rd(20)&0x60),"short SDA glitch passed the input filter");
            bus.external_scl_low=true;tick(5);bus.external_scl_low=false;tick(45);
            expect(!(rd(20)&0x60),"short SCL glitch passed the input filter");
        }
        bus.timing=true;reset();
    }
    void registers() {
        reset();expect(rd(0)==0 && rd(4)==65535 && rd(8)==0 && rd(16)==0,"register reset mismatch");
        for(unsigned x=0;x<256;++x){wr(0,x&63,x&15);expect(rd(0)==(x&63),"CTRL reserved/readback mismatch");wr(8,x,x&15);expect(rd(8)==x,"TXR mismatch");}
        for(unsigned v:{0u,1u,3u,4u,15u,16u,255u,256u,32767u,32768u,65534u,65535u}) {
            wr(4,v);expect(rd(4)==v,"prescaler readback mismatch");expect(rd(68)==v,"address alias mismatch");
        }
        wr(0,0);wr(16,0xff);tick(5);expect(!(rd(20)&3),"disabled command changed status");
        for(unsigned a=24;a<64;a+=4)expect(rd(a)==0,"reserved read mismatch");
    }
    void arbitration() {
        reset();configure(24);wr(8,0xff);wr(16,0x90);
        // A competing controller holds SDA low during a transmitted one.
        while(!bus.active)tick();while(dut.scl_release)tick();
        bus.external_sda_low=true;bool detected=false;
        for(unsigned n=0;n<5000;++n){tick();if(rd(20)&32){detected=true;break;}}
        expect(detected,"arbitration loss was not detected");tick(20);
        expect(dut.scl_release && dut.sda_release,"arbitration loss did not release bus");
        bus.external_sda_low=false;reset();
    }
    void random_equivalence() {
        // Arbitrary APB/pins including malformed cycles and divisor writes during transfer.
        raw=true;reset();std::mt19937 rng(0x20261203);
        for(unsigned i=0;i<200000;++i) {
            dut.resetn=(rng()%113)!=0;dut.psel=rng()&1;dut.penable=rng()&1;
            dut.pwrite=rng()&1;dut.paddr=rng();dut.pwdata=rng();dut.pstrb=rng();dut.pprot=rng();
            dut.scl_i=rng()&1;dut.sda_i=rng()&1;tick();
        }
        raw=false;reset();
    }
};

int main(int argc,char**argv) {
    try {
        Test t;unsigned fault=argc>1?std::stoul(argv[1]):0;
        t.bus.corrupt_read=fault==1;t.bus.nack_address=fault==2;
        t.registers();
        for(unsigned d:{15u,24u,62u,249u})t.transaction(d,32,17+d);
        t.transaction(24,256,71);
        t.bus.rise_ps=100000;t.transaction(62,32,12345);t.bus.rise_ps=0;
        t.bus.stretch_every=3;t.bus.stretch_ps=1500000;t.transaction(24,16,123);
        Test::expect(t.bus.stretches>0,"stretch coverage missing");t.bus.stretch_every=0;
        t.bus.min_low_ps=t.bus.min_high_ps=t.bus.min_data_setup_ps=0;
        t.reset();t.configure(24);t.send(0xa2,true,false,true);t.stop();
        t.reset();t.configure(24);t.bus.nack_data=true;t.send(0xa0,true);t.send(0x12,false,false,true);t.bus.nack_data=false;t.stop();
        t.arbitration();
        t.glitch_filter();
        if(fault==3) {
            t.reset();t.configure(15);t.bus.min_low_ps=500000;t.bus.min_high_ps=260000;
            t.send(0xa0,true);throw std::runtime_error("overspeed detector failed");
        }
        // Reset at each of many asynchronous offsets into an active command.
        for(unsigned offset=0;offset<128;++offset) {
            t.reset();t.configure(15);t.wr(8,offset);t.wr(16,0x90);t.tick(offset*3);
            t.dut.clk=0;t.settle();t.context.timeInc(1);t.dut.resetn=0;t.settle();
            Test::expect(t.dut.scl_release && t.dut.sda_release,"asynchronous reset failed to release bus");
        }
        t.bus.min_low_ps=t.bus.min_high_ps=t.bus.min_data_setup_ps=0;
        t.random_equivalence();
        std::printf("I2C_PASS cycles=%llu apb=%u resets=%u starts=%u restarts=%u stops=%u acks=%u nacks=%u stretches=%u\n",
            (unsigned long long)t.cycles,t.transfers,t.resets,t.bus.starts,t.bus.restarts,t.bus.stops,t.bus.acks,t.bus.nacks,t.bus.stretches);
        return 0;
    } catch(const std::exception&e) {std::fprintf(stderr,"I2C_FAIL %s\n",e.what());return 1;}
}
