// ECOS single-context PLIC. Original ECOS source and licenses: ../vendor/.
// New standard register frontend and corrected independent gateways.
module ecos_plic #(parameter integer OPT=1)(
 input wire clk,resetn,psel,penable,pwrite,
 input wire [31:0] paddr,pwdata,input wire [3:0] pstrb,
 input wire [31:0] irq_i,
 output wire pready,output logic pslverr,output logic [31:0] prdata,output wire irq_o
);
 reg [3:0] priority_reg[1:31];
 reg [31:0] enabled,pending,servicing,edge_mode,previous;
 reg [2:0] queued[1:31];
 reg [2:0] queue_limit;
 reg [3:0] threshold;
 wire access=psel && penable;
 wire priority_address=paddr>=4 && paddr<=124 && paddr[1:0]==0;
 wire [4:0] index=paddr[6:2];
 wire claim=access && !pwrite && !pslverr && paddr==32'h200004;
 wire complete=access && pwrite && !pslverr && paddr==32'h200004;
 wire write_ok=access && pwrite && !pslverr;
 wire [4:0] winner;
 wire [3:0] best;
 assign pready=1'b1;
 assign irq_o=best>threshold;
 generate if(OPT==0)begin: linear
   reg [3:0] level;reg [4:0] id;
   always @* begin
     level=0;id=0;
     for(integer k=1;k<32;k=k+1)
       if(enabled[k] && pending[k] && priority_reg[k]>level)begin level=priority_reg[k];id=5'(k);end
   end
   assign winner=id;assign best=level;
 end else begin: tree
   wire [3:0] level[1:63] /* verilator split_var */;wire [4:0] id[1:63] /* verilator split_var */;
   for(genvar k=0;k<32;k=k+1)begin: leaf
     if(k==0)begin: zero assign level[32+k]=0;assign id[32+k]=0;end
     else begin: source
       assign level[32+k]=(enabled[k] && pending[k]) ? priority_reg[k] : 4'b0;
       assign id[32+k]=level[32+k]!=0 ? 5'(k) : 5'b0;
     end
   end
   for(genvar k=1;k<32;k=k+1)begin: node
     wire right_wins=level[k*2+1]>level[k*2];
     assign level[k]=right_wins ? level[k*2+1] : level[k*2];
     assign id[k]=right_wins ? id[k*2+1] : id[k*2];
   end
   assign best=level[1];
   if(OPT==1)begin: mux_id
     assign winner=id[1];
   end else begin: encode_id
     wire [31:0] match,first;
     assign match[0]=0;
     for(genvar k=1;k<32;k=k+1)begin: match_source
       assign match[k]=enabled[k] && pending[k] && priority_reg[k]==best && best!=0;
       assign first[k]=match[k] && !(|(match & ((32'b1<<k)-1)));
     end
     assign first[0]=0;
     for(genvar b=0;b<5;b=b+1)begin: encode
       wire [31:0] masked;
       for(genvar k=0;k<32;k=k+1)begin: source_bit
         assign masked[k]=first[k] && ((k>>b)&1)!=0;
       end
       assign winner[b]=|masked;
     end
   end
 end endgenerate
 always @* begin
   prdata=0;pslverr=0;
   if(access)begin
     if(paddr[1:0]!=0 || (pwrite && pstrb!=15))pslverr=1;
     else if(priority_address)prdata={28'b0,priority_reg[index]};
     else case(paddr)
       0:prdata=0;
       32'h1000:begin prdata=pending;if(pwrite)pslverr=1;end
       32'h2000:prdata=enabled;
       32'h200000:prdata={28'b0,threshold};
       32'h200004:prdata={27'b0,winner};
       32'h300000:prdata=edge_mode;
       32'h300004:prdata={29'b0,queue_limit};
       default:pslverr=1;
     endcase
   end
 end
 always @(posedge clk or negedge resetn)begin
   if(!resetn)begin
     enabled<=0;pending<=0;servicing<=0;edge_mode<=0;previous<=0;threshold<=0;queue_limit<=7;
     for(integer k=1;k<32;k=k+1)begin priority_reg[k]<=0;queued[k]<=0;end
   end else begin
     previous<=irq_i;
     if(write_ok)begin
       if(priority_address)priority_reg[index]<=pwdata[3:0];
       if(paddr==32'h2000)enabled<=pwdata & 32'hfffffffe;
       if(paddr==32'h200000)threshold<=pwdata[3:0];
       if(paddr==32'h300000)edge_mode<=pwdata & 32'hfffffffe;
       if(paddr==32'h300004)queue_limit<=pwdata[2:0];
     end
     for(integer k=1;k<32;k=k+1)begin: gateway
       // A queued edge is removed only when forwarded, never merely with time.
       if(!edge_mode[k])queued[k]<=0;
       else case({irq_i[k] && !previous[k],!pending[k] && !servicing[k] && queued[k]!=0})
         2'b10:if(queued[k]<queue_limit)queued[k]<=queued[k]+1'b1;
         2'b01:queued[k]<=queued[k]-1'b1;
         default:queued[k]<=queued[k];
       endcase
       if(!pending[k] && !servicing[k] && (edge_mode[k] ? queued[k]!=0 : irq_i[k]))pending[k]<=1;
       if(claim && winner==5'(k))begin pending[k]<=0;servicing[k]<=1;end
       if(complete && enabled[k] && pwdata==k)servicing[k]<=0;
     end
   end
 end
endmodule
