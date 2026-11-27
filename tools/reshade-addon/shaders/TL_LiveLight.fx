// Trucker Life - live light (2026-10-31)
// The picture follows the real weather and the sun, the way a camera would: overcast = flatter, cooler, a touch darker;
// rain = greyer with the distance going milky; fog = a haze over the far road; storm = dark and cold; the low sun =
// warm. Small steps over the game's own light. The values come from the Trucker Life app through its ReShade add-on
// (TruckerLife.addon64) and change slowly; without the app or the add-on they are 0 and the picture is untouched.
// Self-contained (no ReShade.fxh needed).

uniform float TL_Exposure < source = "trucker_life"; field = "exposure"; > = 0.0;   // EV
uniform float TL_Contrast < source = "trucker_life"; field = "contrast"; > = 0.0;   // offset from 1
uniform float TL_Sat < source = "trucker_life"; field = "sat"; > = 0.0;             // offset from 1
uniform float TL_Warmth < source = "trucker_life"; field = "warmth"; > = 0.0;       // -1 cool .. 1 warm
uniform float TL_Haze < source = "trucker_life"; field = "haze"; > = 0.0;           // 0..1

uniform bool UseDepth <
  ui_label = "Haze by distance (needs the game's depth)";
  ui_tooltip = "Off: the haze is spread evenly over the picture. On: only the distance gets milky (ReShade must see the depth buffer).";
> = true;

uniform bool DepthReversed <
  ui_label = "Depth reversed";
  ui_tooltip = "Flip this when the haze sits on the near things instead of the far ones.";
> = true;

uniform float HazeStart <
  ui_type = "slider"; ui_min = 0.0; ui_max = 1.0; ui_step = 0.01;
  ui_label = "Haze starts at";
  ui_tooltip = "How far away the haze begins (share of the depth range).";
> = 0.02;

texture TL_Back : COLOR;
sampler TL_BackS { Texture = TL_Back; };
texture TL_Depth : DEPTH;
sampler TL_DepthS { Texture = TL_Depth; };

void TL_VS(in uint id : SV_VertexID, out float4 pos : SV_Position, out float2 uv : TEXCOORD)
{
  uv.x = (id == 2) ? 2.0 : 0.0;
  uv.y = (id == 1) ? 2.0 : 0.0;
  pos = float4(uv * float2(2.0, -2.0) + float2(-1.0, 1.0), 0.0, 1.0);
}

float3 to_lin(float3 c) { return c * c; }                     // a cheap sRGB <-> linear pair (gamma 2)
float3 to_srgb(float3 c) { return sqrt(max(c, 0.0)); }

float raw_depth(float2 uv) { return tex2Dlod(TL_DepthS, float4(uv, 0.0, 0.0)).x; }

// 2026-11-01 (the maintainer: "it only washes the picture out"): when ReShade does not see the game's depth, the depth reads
// the same everywhere and "the distance" was the whole screen - the haze covered everything. Five points that all
// read alike = no depth: the haze is then a light, even veil.
bool depth_ok()
{
  const float a = raw_depth(float2(0.5, 0.5)), b = raw_depth(float2(0.2, 0.2)), c = raw_depth(float2(0.8, 0.2)),
              d = raw_depth(float2(0.2, 0.85)), e = raw_depth(float2(0.8, 0.85));
  return max(max(max(a, b), max(c, d)), e) - min(min(min(a, b), min(c, d)), e) > 1e-4;
}

float far_share(float2 uv)
{
  float d = tex2Dlod(TL_DepthS, float4(uv, 0.0, 0.0)).x;
  if (DepthReversed) d = 1.0 - d;
  // the game's depth is hyperbolic: most of the range is near; this spreads it towards a linear-ish distance
  const float lin = d / (1000.0 - d * 999.0 + 1e-5);
  return saturate((lin - HazeStart) / (1.0 - HazeStart));
}

float3 TL_PS(float4 pos : SV_Position, float2 uv : TEXCOORD) : SV_Target
{
  const float3 src = tex2Dlod(TL_BackS, float4(uv, 0.0, 0.0)).rgb;
  if (abs(TL_Exposure) + abs(TL_Contrast) + abs(TL_Sat) + abs(TL_Warmth) + TL_Haze < 0.002)
    return src;                                               // nothing asked: the picture as it is
  float3 c = to_lin(src) * exp2(TL_Exposure);
  // white balance: warm = more red, less blue (and the other way), luminance kept
  const float3 wb = float3(1.0 + 0.12 * TL_Warmth, 1.0 + 0.02 * TL_Warmth, 1.0 - 0.14 * TL_Warmth);
  c *= wb / dot(wb, float3(0.2126, 0.7152, 0.0722));
  // contrast round middle grey, in the encoded picture (how the eye judges it)
  float3 e = to_srgb(c);
  e = (e - 0.45) * (1.0 + TL_Contrast) + 0.45;
  // saturation
  const float l = dot(e, float3(0.2126, 0.7152, 0.0722));
  e = lerp(l.xxx, e, 1.0 + TL_Sat);
  // haze: towards a milky grey taken from the picture's own brightness, by distance when the depth is there
  if (TL_Haze > 0.001) {
    const float far = (UseDepth && depth_ok()) ? far_share(uv) : 0.25;
    const float3 milk = lerp(float3(0.72, 0.74, 0.77), float3(0.80, 0.78, 0.74), saturate(TL_Warmth * 0.5 + 0.5));
    e = lerp(e, milk * (0.55 + 0.45 * l), 0.6 * saturate(TL_Haze * far));   // never more than 60 % milk
  }
  return saturate(e);
}

technique TL_LiveLight <
  ui_label = "Trucker Life - live light";
  ui_tooltip = "The light follows the real weather and the sun (driven by the Trucker Life app).";
>
{
  pass { VertexShader = TL_VS; PixelShader = TL_PS; }
}
