// Copyright 2018 ETH Zurich and University of Bologna.
// Copyright and related rights are licensed under the Solderpad Hardware
// License, Version 0.51 (the "License"); you may not use this file except in
// compliance with the License.  You may obtain a copy of the License at
// http://solderpad.org/licenses/SHL-0.51. Unless required by applicable law
// or agreed to in writing, software, hardware and materials distributed under
// this License is distributed on an "AS IS" BASIS, WITHOUT WARRANTIES OR
// CONDITIONS OF ANY KIND, either express or implied. See the License for the
// specific language governing permissions and limitations under the License.
//
// -- Adaptable modifications are redistributed under compatible License --
//
// Copyright (c) 2023-2024 Miao Yuchi <miaoyuchi@ict.ac.cn>
// i2c is licensed under Mulan PSL v2.
// You can use this software according to the terms and conditions of the Mulan PSL v2.
// You may obtain a copy of Mulan PSL v2 at:
//             http://license.coscl.org.cn/MulanPSL2
// THIS SOFTWARE IS PROVIDED ON AN "AS IS" BASIS, WITHOUT WARRANTIES OF ANY KIND,
// EITHER EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO NON-INFRINGEMENT,
// MERCHANTABILITY OR FIT FOR A PARTICULAR PURPOSE.
// See the Mulan PSL v2 for more details.

// Derived from ECOS_SoC2609; original source is preserved in ../vendor/.
`include "i2c_define.svh"

module ecos_i2c (
    input wire apb4_pclk,apb4_presetn,
    input wire [31:0] apb4_paddr,apb4_pwdata,
    input wire [2:0] apb4_pprot,
    input wire [3:0] apb4_pstrb,
    input wire apb4_psel,apb4_penable,apb4_pwrite,
    output wire apb4_pready,apb4_pslverr,
    output reg [31:0] apb4_prdata,
    input wire i2c_scl_i,i2c_sda_i,
    output wire i2c_scl_o,i2c_scl_dir_o,i2c_sda_o,i2c_sda_dir_o,i2c_irq_o
);
  logic [3:0] s_apb4_addr;
  logic s_apb4_wr_hdshk, s_apb4_rd_hdshk;
  logic [ `I2C_SR_WIDTH-1:0] s_i2c_sr;
  logic [`I2C_RXR_WIDTH-1:0] s_i2c_rxr;
  logic [`I2C_CTRL_WIDTH-1:0] s_i2c_ctrl_d, s_i2c_ctrl_q;
  logic s_i2c_ctrl_en;
  logic [`I2C_PSCR_WIDTH-1:0] s_i2c_pscr_d, s_i2c_pscr_q;
  logic s_i2c_pscr_en;
  logic [`I2C_TXR_WIDTH-1:0] s_i2c_txr_d, s_i2c_txr_q;
  logic s_i2c_txr_en;
  logic [`I2C_CMD_WIDTH-1:0] s_i2c_cmd_d, s_i2c_cmd_q;
  logic s_i2c_cmd_en;

  logic s_bit_ien, s_bit_en;
  logic s_bit_iack, s_bit_ack, s_bit_wr, s_bit_rd, s_bit_sto, s_bit_sta;
  logic s_i2c_done, s_i2c_irxack, s_i2c_busy, s_i2c_al;
  logic s_i2c_rxack_d, s_i2c_rxack_q;
  logic s_i2c_tip_d, s_i2c_tip_q;
  logic s_i2c_irq_d, s_i2c_irq_q;
  logic s_i2c_al_d, s_i2c_al_q;
  logic s_irq_d, s_irq_q;

  assign s_apb4_addr     = apb4_paddr[5:2];
  assign s_apb4_wr_hdshk = apb4_psel && apb4_penable && apb4_pwrite;
  assign s_apb4_rd_hdshk = apb4_psel && apb4_penable && (~apb4_pwrite);
  assign apb4_pready     = 1'b1;
  assign apb4_pslverr    = 1'b0;

  assign s_bit_ien       = s_i2c_ctrl_q[6];
  assign s_bit_en        = s_i2c_ctrl_q[7];

  assign s_bit_iack      = s_i2c_cmd_q[0];
  assign s_bit_ack       = s_i2c_cmd_q[3];
  assign s_bit_wr        = s_i2c_cmd_q[4];
  assign s_bit_rd        = s_i2c_cmd_q[5];
  assign s_bit_sto       = s_i2c_cmd_q[6];
  assign s_bit_sta       = s_i2c_cmd_q[7];

  assign s_i2c_sr[0]     = s_i2c_irq_q;
  assign s_i2c_sr[1]     = s_i2c_tip_q;
  assign s_i2c_sr[4:2]   = 3'b0;
  assign s_i2c_sr[5]     = s_i2c_al_q;
  assign s_i2c_sr[6]     = s_i2c_busy;
  assign s_i2c_sr[7]     = s_i2c_rxack_q;

  assign i2c_irq_o       = s_irq_q;

  assign s_i2c_ctrl_en   = s_apb4_wr_hdshk && s_apb4_addr == `I2C_CTRL;
  assign s_i2c_ctrl_d    = apb4_pwdata[`I2C_CTRL_WIDTH-1:0];
  always @(posedge apb4_pclk or negedge apb4_presetn)
    if (!apb4_presetn) s_i2c_ctrl_q <= '0;
    else if (s_i2c_ctrl_en) s_i2c_ctrl_q <= s_i2c_ctrl_d;

  assign s_i2c_pscr_en = s_apb4_wr_hdshk && s_apb4_addr == `I2C_PSCR;
  assign s_i2c_pscr_d  = apb4_pwdata[`I2C_PSCR_WIDTH-1:0];
  always @(posedge apb4_pclk or negedge apb4_presetn)
    if (!apb4_presetn) s_i2c_pscr_q <= `I2C_PSCR_MAX_VAL;
    else if (s_i2c_pscr_en) s_i2c_pscr_q <= s_i2c_pscr_d;

  assign s_i2c_txr_en = s_apb4_wr_hdshk && s_apb4_addr == `I2C_TXR;
  assign s_i2c_txr_d  = apb4_pwdata[`I2C_TXR_WIDTH-1:0];
  always @(posedge apb4_pclk or negedge apb4_presetn)
    if (!apb4_presetn) s_i2c_txr_q <= '0;
    else if (s_i2c_txr_en) s_i2c_txr_q <= s_i2c_txr_d;

  assign s_i2c_cmd_en = (s_i2c_done | s_i2c_al) || (s_apb4_wr_hdshk && s_apb4_addr == `I2C_CMD && s_bit_en);
  always_comb begin
    s_i2c_cmd_d      = s_i2c_cmd_q;
    s_i2c_cmd_d[2:0] = 3'b0;
    if (s_i2c_done | s_i2c_al) begin // clear the cmd flag when trans done or err
      s_i2c_cmd_d[7:4] = 4'b0;
    end else if (s_apb4_wr_hdshk && s_apb4_addr == `I2C_CMD && s_bit_en) begin
      s_i2c_cmd_d = apb4_pwdata[`I2C_CMD_WIDTH-1:0];
    end
  end
  always @(posedge apb4_pclk or negedge apb4_presetn)
    if (!apb4_presetn) s_i2c_cmd_q <= '0;
    else if (s_i2c_cmd_en) s_i2c_cmd_q <= s_i2c_cmd_d;

  assign s_i2c_al_d = s_i2c_al | (s_i2c_al_q & (~s_bit_sta));
  always @(posedge apb4_pclk or negedge apb4_presetn)
    if (!apb4_presetn) s_i2c_al_q <= '0;
    else if (1'b1) s_i2c_al_q <= s_i2c_al_d;

  assign s_i2c_rxack_d = s_i2c_irxack;
  always @(posedge apb4_pclk or negedge apb4_presetn)
    if (!apb4_presetn) s_i2c_rxack_q <= '0;
    else if (1'b1) s_i2c_rxack_q <= s_i2c_rxack_d;

  assign s_i2c_tip_d = s_bit_wr | s_bit_rd;
  always @(posedge apb4_pclk or negedge apb4_presetn)
    if (!apb4_presetn) s_i2c_tip_q <= '0;
    else if (1'b1) s_i2c_tip_q <= s_i2c_tip_d;

  assign s_i2c_irq_d = (s_i2c_done | s_i2c_al | s_i2c_irq_q) & (~s_bit_iack);
  always @(posedge apb4_pclk or negedge apb4_presetn)
    if (!apb4_presetn) s_i2c_irq_q <= '0;
    else if (1'b1) s_i2c_irq_q <= s_i2c_irq_d;

  assign s_irq_d = s_i2c_irq_q && s_bit_ien;
  always @(posedge apb4_pclk or negedge apb4_presetn)
    if (!apb4_presetn) s_irq_q <= '0;
    else if (1'b1) s_irq_q <= s_irq_d;

  // Two-level byte selection: predecode register pairs, then gate each pair.
  wire [15:0] read_pair0 = apb4_paddr[2] ? s_i2c_pscr_q : {8'b0,s_i2c_ctrl_q};
  wire [7:0] read_pair1 = apb4_paddr[2] ? s_i2c_rxr : s_i2c_txr_q;
  wire [7:0] read_pair2 = apb4_paddr[2] ? s_i2c_sr : 8'b0;
  always_comb apb4_prdata = {16'b0,
      ({16{s_apb4_rd_hdshk && apb4_paddr[5:3]==0}} & read_pair0) |
      {8'b0,({8{s_apb4_rd_hdshk && apb4_paddr[5:3]==1}} & read_pair1)} |
      {8'b0,({8{s_apb4_rd_hdshk && apb4_paddr[5:3]==2}} & read_pair2)}};

  ecos_i2c_byte u_i2c_master_byte_ctrl (
      .clk_i     (apb4_pclk),
      .rst_n_i   (apb4_presetn),
      .ena_i     (s_bit_en),
      .clk_cnt_i (s_i2c_pscr_q),
      .start_i   (s_bit_sta),
      .stop_i    (s_bit_sto),
      .read_i    (s_bit_rd),
      .write_i   (s_bit_wr),
      .ack_i     (s_bit_ack),
      .dat_i     (s_i2c_txr_q),
      .cmd_ack_o (s_i2c_done),
      .ack_o     (s_i2c_irxack),
      .dat_o     (s_i2c_rxr),
      .i2c_busy_o(s_i2c_busy),
      .i2c_al_o  (s_i2c_al),
      .scl_i     (i2c_scl_i),
      .scl_o     (i2c_scl_o),
      .scl_dir_o (i2c_scl_dir_o),
      .sda_i     (i2c_sda_i),
      .sda_o     (i2c_sda_o),
      .sda_dir_o (i2c_sda_dir_o)
  );

endmodule
