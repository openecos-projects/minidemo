// ==============================================================
// 
// 
//             Synchronous High-Density Single-Port SRAM Compiler
// 
//                ZJCX 55nm Logic Low Leakage Process
// 
// --------------------------------------------------------------
// 
// --------------------------------------------------------------
// 
//        Meminder Path       :  /opt/meminder         
//        Meminder Version    :  202202.1.1            
//        Date                :  2026/12/01 08:33:08   
//        IP Status           :  active                
//        IP Name             :  TMHDSPZ055ABA         
//        IP Version          :  0.1.0                 
//        PID                 :  AAAAAA                
//        Word                :  512                   
//        Bits Number         :  32                    
//        Write Mode          :  Bit Write             
//        Mux                 :  4                     
//        VT Type             :  LVT                   
//        Bank Number         :  1                     
//        Write Through Type  :  write through on      
//        Repair Type         :  w/o red               
//        Center Decode       :  center decoder on     
//        Power Gating        :  Without Power Gating  
//        Output Loading      :  0.005                 
//        Clock Input Slew    :  0.008                 
//        Data Input Slew     :  0.008                 
//        Power Ring Type     :  port                  
//        Bus Format          :  1                     
//        Width               :  165.03 um             
//        Height              :  91.055 um             
//        Area                :  15026.80665 um^2      
// ==============================================================
// 

`resetall
`timescale 10ps/1ps
`celldefine

module ics55_ecos_sram_512x32_m4_vt2_ports (
`ifdef POWER_PIN
    VSS,
    VDD,
`endif
    MAR,
    D,
    Q,
    MARE,
    GWEB,
    A,
    WEB,
    CLK,
    CEB
  );


  input [8:0] A;
  input CEB;
  input CLK;
  input [31:0] D;
  input GWEB;
  input [3:0] MAR;
  input MARE;
  input [31:0] WEB;
  output [31:0] Q;
`ifdef POWER_PIN
  inout VSS;
  supply0 VSS;
  inout VDD;
  supply1 VDD;
`endif



endmodule
`endcelldefine



