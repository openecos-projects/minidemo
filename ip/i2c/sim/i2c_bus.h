#pragma once
// Independent pin-level open-drain target, shared by IP and full-SoC tests.
// No DUT state, register or expected-result signal is consulted.
#include <algorithm>
#include <array>
#include <cstdint>
#include <stdexcept>
#include <string>
#include <vector>

struct I2cBus {
    enum State {Receive, ReceiveAck, Transmit, TransmitAck, Wait};
    State state=Wait;
    std::array<uint8_t,256> memory{};
    std::vector<uint8_t> received,transmitted;
    bool scl=true,sda=true,slave_low=false,active=false,address=true,pointer_next=false;
    bool selected=false,reading=false,ack_clocked=false,ack_low=false,master_ack=false;
    bool previous_master_scl=true,external_scl_low=false,external_sda_low=false;
    unsigned bits=0,starts=0,restarts=0,stops=0,acks=0,nacks=0,stretches=0;
    uint8_t shift=0,pointer=0,tx=0;
    uint64_t low_at=0,high_at=0,stretch_until=0,stretch_ps=0;
    uint64_t min_low_ps=0,min_high_ps=0,min_data_setup_ps=0,data_changed=0;
    uint64_t rise_ps=0,scl_rise_at=0,sda_rise_at=0;
    uint64_t observed_low=UINT64_MAX,observed_high=UINT64_MAX;
    uint64_t observed_period=UINT64_MAX,previous_rise=0;
    bool raw_scl=true,raw_sda=true;
    unsigned stretch_every=0,release_count=0;
    bool nack_address=false,nack_data=false,corrupt_read=false,timing=true;

    void reset_bus() {
        state=Wait;slave_low=false;active=false;address=true;pointer_next=false;
        selected=false;reading=false;bits=0;shift=0;ack_clocked=false;
        scl=true;sda=true;previous_master_scl=true;stretch_until=0;
        external_scl_low=external_sda_low=false;low_at=high_at=data_changed=0;
        raw_scl=raw_sda=true;scl_rise_at=sda_rise_at=0;
    }
    void start() {
        if(active)++restarts;
        ++starts;active=true;state=Receive;bits=0;shift=0;address=true;
        selected=false;reading=false;slave_low=false;ack_clocked=false;
    }
    void load_tx() {
        state=Transmit;bits=0;tx=memory[pointer++];
        if(corrupt_read)tx^=1;
        transmitted.push_back(tx);slave_low=!(tx&0x80);
    }
    void rise(uint64_t now) {
        if(previous_rise)observed_period=std::min(observed_period,now-previous_rise);
        previous_rise=now;
        if(low_at)observed_low=std::min(observed_low,now-low_at);
        if(timing && low_at && now-low_at<min_low_ps)throw std::runtime_error("I2C SCL low time too short");
        if(timing && active && data_changed && now-data_changed<min_data_setup_ps)
            throw std::runtime_error("I2C data setup too short");
        high_at=now;
        if(!active)return;
        switch(state) {
        case Receive:
            shift=uint8_t((shift<<1)|sda);
            if(++bits==8) {
                received.push_back(shift);
                if(address) {
                    selected=(shift>>1)==0x50 && !nack_address;
                    reading=shift&1;pointer_next=!reading;address=false;ack_low=selected;
                } else {
                    ack_low=selected && !nack_data;
                    if(ack_low) {if(pointer_next){pointer=shift;pointer_next=false;}else memory[pointer++]=shift;}
                }
                state=ReceiveAck;ack_clocked=false;
            }
            break;
        case ReceiveAck:
            if(sda==ack_low)throw std::runtime_error("I2C target ACK phase mismatch");
            ack_clocked=true;if(sda)++nacks;else ++acks;break;
        case Transmit:
            if(sda!=bool((tx>>(7-bits))&1))throw std::runtime_error("I2C read bus contention/data mismatch");
            if(++bits==8){state=TransmitAck;ack_clocked=false;}break;
        case TransmitAck:
            master_ack=!sda;ack_clocked=true;if(sda)++nacks;else ++acks;break;
        case Wait:break;
        }
    }
    void fall(uint64_t now) {
        if(high_at)observed_high=std::min(observed_high,now-high_at);
        if(timing && high_at && now-high_at<min_high_ps)throw std::runtime_error("I2C SCL high time too short");
        low_at=now;
        if(!active)return;
        switch(state) {
        case ReceiveAck:
            if(!ack_clocked)slave_low=ack_low;
            else {
                slave_low=false;bits=0;shift=0;
                if(!ack_low)state=Wait;
                else if(reading)load_tx();else state=Receive;
            }
            break;
        case Transmit:slave_low=!(tx&(0x80>>bits));break;
        case TransmitAck:
            slave_low=false;
            if(ack_clocked){if(master_ack)load_tx();else state=Wait;}
            break;
        case Wait:slave_low=false;break;
        case Receive:break;
        }
    }
    void update(uint64_t now,bool master_scl_release,bool master_sda_release,bool reset=false) {
        if(reset){reset_bus();return;}
        if(master_scl_release && !previous_master_scl) {
            ++release_count;
            if(stretch_every && release_count%stretch_every==0) {
                stretch_until=now+stretch_ps;++stretches;
            }
        }
        previous_master_scl=master_scl_release;
        bool next_scl=master_scl_release && !external_scl_low && now>=stretch_until;
        bool next_sda=master_sda_release && !slave_low && !external_sda_low;
        if(next_scl && !raw_scl)scl_rise_at=now+rise_ps;
        if(next_sda && !raw_sda)sda_rise_at=now+rise_ps;
        raw_scl=next_scl;raw_sda=next_sda;
        next_scl=next_scl && now>=scl_rise_at;
        next_sda=next_sda && now>=sda_rise_at;
        const bool old_scl=scl,old_sda=sda;
        scl=next_scl;sda=next_sda;
        // Include an SDA transition coincident with SCL rising in setup checks.
        if(old_sda!=sda)data_changed=now;
        if(old_scl && scl && old_sda!=sda) {
            if(!sda)start();
            else {++stops;active=false;state=Wait;slave_low=false;}
        }
        if(!old_scl && scl)rise(now);
        if(old_scl && !scl)fall(now);
        // Target changes only on falling SCL, then wires resolve to a fixed point.
        bool released=master_sda_release && !slave_low && !external_sda_low;
        if(released && !raw_sda)sda_rise_at=now+rise_ps;
        raw_sda=released;sda=released && now>=sda_rise_at;
        if(old_sda!=sda)data_changed=now;
    }
};
