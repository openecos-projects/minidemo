// ====================================================
// 
// 
//             Synchronous VIA ROM Compiler
// 
//             ZJCX 55nm Process 
// 
// ----------------------------------------------------
// 
// ----------------------------------------------------
// 
//        Meminder Path       :  /opt/meminder-rom     
//        Meminder Version    :  202202.1.1            
//        Date                :  2026/12/16 03:54:21   
//        IP Status           :  active                
//        IP Name             :  TMVROMZ055AAA         
//        IP Version          :  0.1.0                 
//        PID                 :  AAAAAA                
//        Word                :  1024                  
//        Bits Number         :  32                    
//        Mux                 :  8                     
//        VT Type             :  HVT                   
//        Bank Number         :  1                     
//        Write Through Type  :  write through off     
//        Center Decode       :  center decoder on     
//        Power Gating        :  Without Power Gating  
//        ECC Option          :  ECC off               
//        Output Loading      :  0.005                 
//        Clock Input Slew    :  0.008                 
//        Data Input Slew     :  0.008                 
//        Power Ring Type     :  port                  
//        Bus Format          :  1                     
//        Width               :  162.68 um             
//        Height              :  50.985 um             
//        Area                :  8294.2398 um^2        
// ====================================================
// 

`resetall
`timescale 10ps/1ps
`celldefine

module ics55_ecos_rom_1024x32_m8_b1_vt1_ports (
`ifdef POWER_PIN
    VSS,
    VDD,
`endif
    MAR,
    Q,
    MARE,
    A,
    CLK,
    CEB
  );


  input [9:0] A;
  input CEB;
  input CLK;
  input [3:0] MAR;
  input MARE;
  output [31:0] Q;
`ifdef POWER_PIN
  inout VSS;
  supply0 VSS;
  inout VDD;
  supply1 VDD;
`endif



endmodule
`endcelldefine



