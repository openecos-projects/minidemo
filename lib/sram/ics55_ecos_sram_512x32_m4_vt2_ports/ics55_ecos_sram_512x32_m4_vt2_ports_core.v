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

reg [31:0] data_reg;
reg [31:0] MEMORY [511:0];

wire    mem_read;
wire    mem_write;

assign mem_write0 = ~CEB & ~GWEB & ~WEB[0];
assign mem_read0 = ~CEB & GWEB ;
assign mem_write1 = ~CEB & ~GWEB & ~WEB[1];
assign mem_read1 = ~CEB & GWEB ;
assign mem_write2 = ~CEB & ~GWEB & ~WEB[2];
assign mem_read2 = ~CEB & GWEB ;
assign mem_write3 = ~CEB & ~GWEB & ~WEB[3];
assign mem_read3 = ~CEB & GWEB ;
assign mem_write4 = ~CEB & ~GWEB & ~WEB[4];
assign mem_read4 = ~CEB & GWEB ;
assign mem_write5 = ~CEB & ~GWEB & ~WEB[5];
assign mem_read5 = ~CEB & GWEB ;
assign mem_write6 = ~CEB & ~GWEB & ~WEB[6];
assign mem_read6 = ~CEB & GWEB ;
assign mem_write7 = ~CEB & ~GWEB & ~WEB[7];
assign mem_read7 = ~CEB & GWEB ;
assign mem_write8 = ~CEB & ~GWEB & ~WEB[8];
assign mem_read8 = ~CEB & GWEB ;
assign mem_write9 = ~CEB & ~GWEB & ~WEB[9];
assign mem_read9 = ~CEB & GWEB ;
assign mem_write10 = ~CEB & ~GWEB & ~WEB[10];
assign mem_read10 = ~CEB & GWEB ;
assign mem_write11 = ~CEB & ~GWEB & ~WEB[11];
assign mem_read11 = ~CEB & GWEB ;
assign mem_write12 = ~CEB & ~GWEB & ~WEB[12];
assign mem_read12 = ~CEB & GWEB ;
assign mem_write13 = ~CEB & ~GWEB & ~WEB[13];
assign mem_read13 = ~CEB & GWEB ;
assign mem_write14 = ~CEB & ~GWEB & ~WEB[14];
assign mem_read14 = ~CEB & GWEB ;
assign mem_write15 = ~CEB & ~GWEB & ~WEB[15];
assign mem_read15 = ~CEB & GWEB ;
assign mem_write16 = ~CEB & ~GWEB & ~WEB[16];
assign mem_read16 = ~CEB & GWEB ;
assign mem_write17 = ~CEB & ~GWEB & ~WEB[17];
assign mem_read17 = ~CEB & GWEB ;
assign mem_write18 = ~CEB & ~GWEB & ~WEB[18];
assign mem_read18 = ~CEB & GWEB ;
assign mem_write19 = ~CEB & ~GWEB & ~WEB[19];
assign mem_read19 = ~CEB & GWEB ;
assign mem_write20 = ~CEB & ~GWEB & ~WEB[20];
assign mem_read20 = ~CEB & GWEB ;
assign mem_write21 = ~CEB & ~GWEB & ~WEB[21];
assign mem_read21 = ~CEB & GWEB ;
assign mem_write22 = ~CEB & ~GWEB & ~WEB[22];
assign mem_read22 = ~CEB & GWEB ;
assign mem_write23 = ~CEB & ~GWEB & ~WEB[23];
assign mem_read23 = ~CEB & GWEB ;
assign mem_write24 = ~CEB & ~GWEB & ~WEB[24];
assign mem_read24 = ~CEB & GWEB ;
assign mem_write25 = ~CEB & ~GWEB & ~WEB[25];
assign mem_read25 = ~CEB & GWEB ;
assign mem_write26 = ~CEB & ~GWEB & ~WEB[26];
assign mem_read26 = ~CEB & GWEB ;
assign mem_write27 = ~CEB & ~GWEB & ~WEB[27];
assign mem_read27 = ~CEB & GWEB ;
assign mem_write28 = ~CEB & ~GWEB & ~WEB[28];
assign mem_read28 = ~CEB & GWEB ;
assign mem_write29 = ~CEB & ~GWEB & ~WEB[29];
assign mem_read29 = ~CEB & GWEB ;
assign mem_write30 = ~CEB & ~GWEB & ~WEB[30];
assign mem_read30 = ~CEB & GWEB ;
assign mem_write31 = ~CEB & ~GWEB & ~WEB[31];
assign mem_read31 = ~CEB & GWEB ;

always @(posedge CLK) begin
  if (mem_write0) begin
    MEMORY[A][0] <= #1 D[0];
    data_reg[0]  <= #1 D[0];
  end
  else if (mem_read0) begin
    data_reg[0] <= #1 MEMORY[A][0];
  end
  if (mem_write1) begin
    MEMORY[A][1] <= #1 D[1];
    data_reg[1]  <= #1 D[1];
  end
  else if (mem_read1) begin
    data_reg[1] <= #1 MEMORY[A][1];
  end
  if (mem_write2) begin
    MEMORY[A][2] <= #1 D[2];
    data_reg[2]  <= #1 D[2];
  end
  else if (mem_read2) begin
    data_reg[2] <= #1 MEMORY[A][2];
  end
  if (mem_write3) begin
    MEMORY[A][3] <= #1 D[3];
    data_reg[3]  <= #1 D[3];
  end
  else if (mem_read3) begin
    data_reg[3] <= #1 MEMORY[A][3];
  end
  if (mem_write4) begin
    MEMORY[A][4] <= #1 D[4];
    data_reg[4]  <= #1 D[4];
  end
  else if (mem_read4) begin
    data_reg[4] <= #1 MEMORY[A][4];
  end
  if (mem_write5) begin
    MEMORY[A][5] <= #1 D[5];
    data_reg[5]  <= #1 D[5];
  end
  else if (mem_read5) begin
    data_reg[5] <= #1 MEMORY[A][5];
  end
  if (mem_write6) begin
    MEMORY[A][6] <= #1 D[6];
    data_reg[6]  <= #1 D[6];
  end
  else if (mem_read6) begin
    data_reg[6] <= #1 MEMORY[A][6];
  end
  if (mem_write7) begin
    MEMORY[A][7] <= #1 D[7];
    data_reg[7]  <= #1 D[7];
  end
  else if (mem_read7) begin
    data_reg[7] <= #1 MEMORY[A][7];
  end
  if (mem_write8) begin
    MEMORY[A][8] <= #1 D[8];
    data_reg[8]  <= #1 D[8];
  end
  else if (mem_read8) begin
    data_reg[8] <= #1 MEMORY[A][8];
  end
  if (mem_write9) begin
    MEMORY[A][9] <= #1 D[9];
    data_reg[9]  <= #1 D[9];
  end
  else if (mem_read9) begin
    data_reg[9] <= #1 MEMORY[A][9];
  end
  if (mem_write10) begin
    MEMORY[A][10] <= #1 D[10];
    data_reg[10]  <= #1 D[10];
  end
  else if (mem_read10) begin
    data_reg[10] <= #1 MEMORY[A][10];
  end
  if (mem_write11) begin
    MEMORY[A][11] <= #1 D[11];
    data_reg[11]  <= #1 D[11];
  end
  else if (mem_read11) begin
    data_reg[11] <= #1 MEMORY[A][11];
  end
  if (mem_write12) begin
    MEMORY[A][12] <= #1 D[12];
    data_reg[12]  <= #1 D[12];
  end
  else if (mem_read12) begin
    data_reg[12] <= #1 MEMORY[A][12];
  end
  if (mem_write13) begin
    MEMORY[A][13] <= #1 D[13];
    data_reg[13]  <= #1 D[13];
  end
  else if (mem_read13) begin
    data_reg[13] <= #1 MEMORY[A][13];
  end
  if (mem_write14) begin
    MEMORY[A][14] <= #1 D[14];
    data_reg[14]  <= #1 D[14];
  end
  else if (mem_read14) begin
    data_reg[14] <= #1 MEMORY[A][14];
  end
  if (mem_write15) begin
    MEMORY[A][15] <= #1 D[15];
    data_reg[15]  <= #1 D[15];
  end
  else if (mem_read15) begin
    data_reg[15] <= #1 MEMORY[A][15];
  end
  if (mem_write16) begin
    MEMORY[A][16] <= #1 D[16];
    data_reg[16]  <= #1 D[16];
  end
  else if (mem_read16) begin
    data_reg[16] <= #1 MEMORY[A][16];
  end
  if (mem_write17) begin
    MEMORY[A][17] <= #1 D[17];
    data_reg[17]  <= #1 D[17];
  end
  else if (mem_read17) begin
    data_reg[17] <= #1 MEMORY[A][17];
  end
  if (mem_write18) begin
    MEMORY[A][18] <= #1 D[18];
    data_reg[18]  <= #1 D[18];
  end
  else if (mem_read18) begin
    data_reg[18] <= #1 MEMORY[A][18];
  end
  if (mem_write19) begin
    MEMORY[A][19] <= #1 D[19];
    data_reg[19]  <= #1 D[19];
  end
  else if (mem_read19) begin
    data_reg[19] <= #1 MEMORY[A][19];
  end
  if (mem_write20) begin
    MEMORY[A][20] <= #1 D[20];
    data_reg[20]  <= #1 D[20];
  end
  else if (mem_read20) begin
    data_reg[20] <= #1 MEMORY[A][20];
  end
  if (mem_write21) begin
    MEMORY[A][21] <= #1 D[21];
    data_reg[21]  <= #1 D[21];
  end
  else if (mem_read21) begin
    data_reg[21] <= #1 MEMORY[A][21];
  end
  if (mem_write22) begin
    MEMORY[A][22] <= #1 D[22];
    data_reg[22]  <= #1 D[22];
  end
  else if (mem_read22) begin
    data_reg[22] <= #1 MEMORY[A][22];
  end
  if (mem_write23) begin
    MEMORY[A][23] <= #1 D[23];
    data_reg[23]  <= #1 D[23];
  end
  else if (mem_read23) begin
    data_reg[23] <= #1 MEMORY[A][23];
  end
  if (mem_write24) begin
    MEMORY[A][24] <= #1 D[24];
    data_reg[24]  <= #1 D[24];
  end
  else if (mem_read24) begin
    data_reg[24] <= #1 MEMORY[A][24];
  end
  if (mem_write25) begin
    MEMORY[A][25] <= #1 D[25];
    data_reg[25]  <= #1 D[25];
  end
  else if (mem_read25) begin
    data_reg[25] <= #1 MEMORY[A][25];
  end
  if (mem_write26) begin
    MEMORY[A][26] <= #1 D[26];
    data_reg[26]  <= #1 D[26];
  end
  else if (mem_read26) begin
    data_reg[26] <= #1 MEMORY[A][26];
  end
  if (mem_write27) begin
    MEMORY[A][27] <= #1 D[27];
    data_reg[27]  <= #1 D[27];
  end
  else if (mem_read27) begin
    data_reg[27] <= #1 MEMORY[A][27];
  end
  if (mem_write28) begin
    MEMORY[A][28] <= #1 D[28];
    data_reg[28]  <= #1 D[28];
  end
  else if (mem_read28) begin
    data_reg[28] <= #1 MEMORY[A][28];
  end
  if (mem_write29) begin
    MEMORY[A][29] <= #1 D[29];
    data_reg[29]  <= #1 D[29];
  end
  else if (mem_read29) begin
    data_reg[29] <= #1 MEMORY[A][29];
  end
  if (mem_write30) begin
    MEMORY[A][30] <= #1 D[30];
    data_reg[30]  <= #1 D[30];
  end
  else if (mem_read30) begin
    data_reg[30] <= #1 MEMORY[A][30];
  end
  if (mem_write31) begin
    MEMORY[A][31] <= #1 D[31];
    data_reg[31]  <= #1 D[31];
  end
  else if (mem_read31) begin
    data_reg[31] <= #1 MEMORY[A][31];
  end
end


assign Q = data_reg;


endmodule

