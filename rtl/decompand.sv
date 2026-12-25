// SPDX-FileCopyrightText: Copyright (c) 2025-26 Advanced Micro Devices, Inc. All rights reserved.
// SPDX-FileCopyrightText: Copyright (c) 2025-26 Timor Knudsen (AMD)

// SPDX-License-Identifier: MIT

module decompand
  #(
    // Pixel per cycle. 1, 2 or 4
    parameter PIXEL_PER_CYCLE                     = 1,
    // Input pixel bit width. 10, 12, 14 or 16
    parameter PIXEL_BIT_WIDTH_IN                  = 12,
    parameter PIXEL_BIT_WIDTH_OUT                 = 24,
    parameter S_AXIS_DATA_WIDTH                   = 8*$rtoi($floor((PIXEL_PER_CYCLE * PIXEL_BIT_WIDTH_IN + 7)/8)),
    parameter M_AXIS_DATA_WIDTH                   = 8*$rtoi($floor((PIXEL_PER_CYCLE * PIXEL_BIT_WIDTH_OUT + 7)/8)),
    parameter TUSER_WIDTH                         = 1,
    // BIN_SHIFT and TOP_WIDTH belong to the table, the export script prints them
    parameter BIN_SHIFT                           = 7,
    parameter TOP_WIDTH                           = 3,
    parameter LUT_FILE                            = "../../rtl/decompand_12x24.mem"
  )
  (
    input  wire                           clk,
    input  wire                           rstn,

    input  wire  [S_AXIS_DATA_WIDTH-1:0]  s_axis_tdata,
    input  wire                           s_axis_tvalid,
    output wire                           s_axis_tready,
    input  wire                           s_axis_tlast,
    input  wire  [TUSER_WIDTH-1:0]        s_axis_tuser,

    output wire  [M_AXIS_DATA_WIDTH-1:0]  m_axis_tdata,
    output wire                           m_axis_tvalid,
    input  wire                           m_axis_tready,
    output wire                           m_axis_tlast,
    output wire  [TUSER_WIDTH-1:0]        m_axis_tuser
  );

  localparam BIN_WIDTH        = PIXEL_BIT_WIDTH_IN - BIN_SHIFT;
  localparam MANTISSA_WIDTH   = TOP_WIDTH + BIN_SHIFT;
  // 2**BIN_SHIFT consecutive values fit into the output only up to this shift
  localparam MAX_SHIFT        = PIXEL_BIT_WIDTH_OUT - BIN_SHIFT;
  localparam [2:0] SATURATE   = 3'd7;

  // one entry per 2**BIN_SHIFT pixel values: {mantissa bits above the lower pixel bits, shift}
  reg [TOP_WIDTH+4:0]           knee_lut[0:2**BIN_WIDTH-1];

  initial begin
    $readmemh(LUT_FILE, knee_lut);
  end

  function automatic [PIXEL_BIT_WIDTH_OUT-1:0] shift_coarse(input [2:0] coarse, input [PIXEL_BIT_WIDTH_OUT-1:0] data);
    case (coarse)
      3'd0:     shift_coarse = data;
      3'd1:     shift_coarse = data << 4;
      3'd2:     shift_coarse = data << 8;
      3'd3:     shift_coarse = data << 12;
      3'd4:     shift_coarse = (MAX_SHIFT < 16) ? 'x : data << 16;
      3'd5:     shift_coarse = (MAX_SHIFT < 20) ? 'x : data << 20;
      3'd6:     shift_coarse = (MAX_SHIFT < 24) ? 'x : data << 24;
      SATURATE: shift_coarse = {PIXEL_BIT_WIDTH_OUT{1'b1}};
    endcase
  endfunction

  reg                           pipe_0_tvalid = 'b0;
  wire                          pipe_0_tready;
  reg                           pipe_0_tlast;
  reg [TUSER_WIDTH-1:0]         pipe_0_tuser;

  wire [M_AXIS_DATA_WIDTH-1:0]  decompanded;

  reg [M_AXIS_DATA_WIDTH-1:0]   pipe_1_tdata;
  reg                           pipe_1_tvalid = 'b0;
  wire                          pipe_1_tready;
  reg                           pipe_1_tlast;
  reg [TUSER_WIDTH-1:0]         pipe_1_tuser;

  // pipeline stage 0: table lookup
  assign pipe_0_tready = pipe_1_tready | ~pipe_0_tvalid;

  always_ff @ (posedge clk) begin
    if (pipe_0_tready == 1'b1) begin
      pipe_0_tvalid   <= s_axis_tvalid;
      pipe_0_tlast    <= s_axis_tlast;
      pipe_0_tuser    <= s_axis_tuser;
    end

    if (rstn == 1'b0) begin
      pipe_0_tvalid   <= '0;
    end
  end

  generate
    for (genvar pixel = 0; pixel < PIXEL_PER_CYCLE; pixel = pixel + 1) begin

      wire [PIXEL_BIT_WIDTH_IN-1:0] companded = s_axis_tdata[pixel*PIXEL_BIT_WIDTH_IN +: PIXEL_BIT_WIDTH_IN];
      wire [TOP_WIDTH+4:0]          knee      = knee_lut[companded[PIXEL_BIT_WIDTH_IN-1:BIN_SHIFT]];
      wire [MANTISSA_WIDTH-1:0]     mantissa;

      if (BIN_SHIFT == 0) begin
        assign mantissa = knee[TOP_WIDTH+4:5];
      end else begin
        assign mantissa = {knee[TOP_WIDTH+4:5], companded[BIN_SHIFT-1:0]};
      end

      reg [MANTISSA_WIDTH-1:0]      pipe_0_mantissa;
      reg [4:0]                     pipe_0_shift;

      always_ff @ (posedge clk) begin
        if (pipe_0_tready == 1'b1) begin
          pipe_0_mantissa <= mantissa;
          pipe_0_shift    <= knee[4:0];
        end
      end

      wire [PIXEL_BIT_WIDTH_OUT-1:0] shifted_fine = PIXEL_BIT_WIDTH_OUT'(pipe_0_mantissa) << pipe_0_shift[1:0];

      assign decompanded[pixel*PIXEL_BIT_WIDTH_OUT +: PIXEL_BIT_WIDTH_OUT] = shift_coarse(pipe_0_shift[4:2], shifted_fine);
    end
  endgenerate

  // pipeline stage 1: fine and coarse shift
  assign pipe_1_tready = m_axis_tready | ~pipe_1_tvalid;

  always_ff @ (posedge clk) begin
    if (pipe_1_tready == 1'b1) begin
      pipe_1_tdata    <= decompanded;
      pipe_1_tvalid   <= pipe_0_tvalid;
      pipe_1_tlast    <= pipe_0_tlast;
      pipe_1_tuser    <= pipe_0_tuser;
    end

    if (rstn == 1'b0) begin
      pipe_1_tvalid   <= '0;
    end
  end

  assign s_axis_tready  = pipe_0_tready;
  assign m_axis_tdata   = pipe_1_tdata;
  assign m_axis_tvalid  = pipe_1_tvalid;
  assign m_axis_tlast   = pipe_1_tlast;
  assign m_axis_tuser   = pipe_1_tuser;

endmodule
