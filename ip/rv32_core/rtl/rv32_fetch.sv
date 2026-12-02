// Three fetch credits, at most one accepted unanswered bus request.
// A request blocked by the bus remains asserted even across redirects.
module rv32_fetch #(
    parameter logic [31:0] RESET_PC=32'h30000000
) (
    input logic clk, reset,
    input logic redirect,
    input logic [31:0] redirect_pc,
    output logic req_valid,
    input logic req_ready,
    output logic [31:0] req_addr,
    input logic rsp_valid,
    output logic rsp_ready,
    input logic [31:0] rsp_data,
    input logic rsp_error,
    output logic inst_valid,
    input logic inst_ready,
    output logic [31:0] inst_pc, inst_data,
    output logic inst_error
);
    logic [31:0] next_pc, pending_pc, held_pc;
    logic pending, pending_killed, held, held_killed;
    logic [1:0] count;
    logic [2:0] head, tail;
    logic [31:0] queue_pc [3];
    logic [31:0] queue_data [3];
    logic queue_error [3];
    wire pop = inst_valid && inst_ready;
    wire receive = rsp_valid && rsp_ready;
    wire push = receive && !pending_killed;
    // Reserve from registered occupancy; request validity has no consumer or
    // redirect combinational path. Redirected requests are drained and killed.
    wire room = count<2 || (count==2 && !pending);
    wire new_request = (!pending || receive) && room;
    wire accept = req_valid && req_ready;

    assign req_valid = !reset && (held || new_request);
    assign req_addr = held ? held_pc : next_pc;
    assign rsp_ready = !reset && pending;
    assign inst_valid = !reset && count != 0;
    // One-hot circular pointers isolate payload writes from consumer ready,
    // bypass/branch decisions and redirects. Only queue metadata is flushed.
    assign inst_pc = ({32{head[0]}} & queue_pc[0]) |
                     ({32{head[1]}} & queue_pc[1]) |
                     ({32{head[2]}} & queue_pc[2]);
    assign inst_data = ({32{head[0]}} & queue_data[0]) |
                       ({32{head[1]}} & queue_data[1]) |
                       ({32{head[2]}} & queue_data[2]);
    assign inst_error = |(head & {queue_error[2],queue_error[1],queue_error[0]});

    always_ff @(posedge clk) begin
        if (reset) begin
            next_pc <= RESET_PC;
            pending <= 0; pending_killed <= 0; pending_pc <= 0;
            held <= 0; held_killed <= 0; held_pc <= 0;
            count <= 0;
            head <= 3'b001; tail <= 3'b001;
        end else begin
            if (receive) pending <= 0;
            if (accept) begin
                pending <= 1;
                pending_pc <= req_addr;
                pending_killed <= redirect || (held && held_killed);
                held <= 0;
                if (!(held && held_killed)) next_pc <= req_addr + 4;
            end else if (req_valid && !held) begin
                held <= 1;
                held_pc <= req_addr;
                held_killed <= redirect;
            end
            if (redirect) begin
                next_pc <= redirect_pc;
                count <= 0;
                head <= 3'b001; tail <= 3'b001;
                pending_killed <= 1;
                if (held && !accept) held_killed <= 1;
            end else begin
                if(pop) head <= {head[1:0],head[2]};
                if(push) tail <= {tail[1:0],tail[2]};
                case ({push,pop})
                    2'b10: count <= count+1'b1;
                    2'b01: count <= count-1'b1;
                    default: ;
                endcase

            end
        end
    end
    for(genvar entry=0;entry<3;entry=entry+1)begin: queue_entry
        // A simultaneous redirect may write a discarded payload. Count and
        // pointers invalidate it; a valid enqueue overwrites before any use.
        always_ff @(posedge clk)if(push && tail[entry])begin
            queue_pc[entry]<=pending_pc;
            queue_data[entry]<=rsp_data;
            queue_error[entry]<=rsp_error;
        end
    end
`ifndef SYNTHESIS
    always @(posedge clk) if (!reset) begin
        assert(count <= 3);
        assert($onehot(head) && $onehot(tail));
        assert(!(pending && held));
        assert(!(accept && pending && !receive));
        assert(!(push && count==3 && !pop && !redirect));
    end
`endif
endmodule
