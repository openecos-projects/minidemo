#include "i2c_bus.h"
#include <cstdio>

// Independent timing stimuli: data must be stable before the sampling edge.
int main() {
    unsigned cases=0;
    for(uint64_t setup : {0u, 49u, 99u, 100u, 101u, 500u}) {
        I2cBus bus;bus.min_data_setup_ps=100;
        bus.update(10,true,true);
        bus.update(20,true,false); // START
        bus.update(30,false,false);
        if(setup)bus.update(1000,false,true);
        bool rejected=false;
        try {bus.update(1000+setup,true,true);}
        catch(const std::runtime_error& e) {
            if(std::string(e.what())!="I2C data setup too short")return 2;
            rejected=true;
        }
        if(rejected!=(setup<100)) {
            std::printf("I2C_MODEL_WRONG_DETECTION setup_ps=%llu\n",(unsigned long long)setup);
            return 1;
        }
        ++cases;
    }
    std::printf("I2C_MODEL_TIMING_PASS cases=%u\n",cases);
    return 0;
}
