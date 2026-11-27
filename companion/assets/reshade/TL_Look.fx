// Trucker Life - look (2026-11-01)
// Our own base grade, under the live light: a little more depth and colour than the game's flat default, without the
// washed-out or neon look - a gentle S-curve, vibrance (the dull colours more than the strong ones), a firmer black, a
// light sharpen on the brightness only, and a soft vignette. Every part has its slider in ReShade's menu (Ctrl+End).
// Written from scratch; self-contained (no ReShade.fxh needed).

uniform float Contrast <
  ui_type = "slider"; ui_min = 0.0; ui_max = 0.6; ui_step = 0.01;
  ui_label = "Contrast (S-curve)";
  ui_tooltip = "Deeper shadows and brighter highlights round the middle grey; the extremes are kept.";
> = 0.20;

uniform float Vibrance <
  ui_type = "slider"; ui_min = -0.5; ui_max = 1.0; ui_step = 0.01;
  ui_label = "Vibrance";
  ui_tooltip = "More colour where there is little (grass, sky, paint), almost none where there is a lot already.";
> = 0.22;

uniform float BlackPoint <
  ui_type = "slider"; ui_min = 0.0; ui_max = 0.08; ui_step = 0.005;
  ui_label = "Black point";
  ui_tooltip = "A firmer black: the darkest tones go a little lower (the game's are greyish).";
> = 0.02;

uniform float Sharpen <
  ui_type = "slider"; ui_min = 0.0; ui_max = 1.0; ui_step = 0.01;
  ui_label = "Sharpen";
  ui_tooltip = "Detail on the brightness only (no colour fringes), limited so edges do not ring.";
> = 0.35;

uniform float Vignette <
  ui_type = "slider"; ui_min = 0.0; ui_max = 0.6; ui_step = 0.01;
  ui_label = "Vignette";
  ui_tooltip = "The corners a little darker, the eye goes to the road.";
> = 0.16;

texture TL_LookBack : COLOR;
sampler TL_LookBackS { Texture = TL_LookBack; };

void TL_LookVS(in uint id : SV_VertexID, out float4 pos : SV_Position, out float2 uv : TEXCOORD)
{
  uv.x = (id == 2) ? 2.0 : 0.0;
  uv.y = (id == 1) ? 2.0 : 0.0;
  pos = float4(uv * float2(2.0, -2.0) + float2(-1.0, 1.0), 0.0, 1.0);
}

float luma(float3 c) { return dot(c, float3(0.2126, 0.7152, 0.0722)); }

float3 TL_LookPS(float4 pos : SV_Position, float2 uv : TEXCOORD) : SV_Target
{
  const float2 px = float2(BUFFER_RCP_WIDTH, BUFFER_RCP_HEIGHT);
  float3 e = tex2Dlod(TL_LookBackS, float4(uv, 0.0, 0.0)).rgb;

  // sharpen: the brightness against its four neighbours, the change limited (no halos)
  if (Sharpen > 0.001) {
    const float n = luma(tex2Dlod(TL_LookBackS, float4(uv + float2(0.0, -px.y), 0.0, 0.0)).rgb)
                  + luma(tex2Dlod(TL_LookBackS, float4(uv + float2(0.0, px.y), 0.0, 0.0)).rgb)
                  + luma(tex2Dlod(TL_LookBackS, float4(uv + float2(-px.x, 0.0), 0.0, 0.0)).rgb)
                  + luma(tex2Dlod(TL_LookBackS, float4(uv + float2(px.x, 0.0), 0.0, 0.0)).rgb);
    const float d = clamp((luma(e) - n * 0.25) * Sharpen * 1.5, -0.05, 0.05);
    e += d;
  }

  // black point
  e = saturate((e - BlackPoint) / (1.0 - BlackPoint));

  // S-curve round the middle, blended in (the ends stay where they are)
  e = lerp(e, e * e * (3.0 - 2.0 * e), Contrast);

  // vibrance: weighted by how little colour the pixel has
  const float l = luma(e);
  const float sat = max(e.r, max(e.g, e.b)) - min(e.r, min(e.g, e.b));
  e = lerp(l.xxx, e, 1.0 + Vibrance * (1.0 - sat));

  // vignette, round on any screen shape
  if (Vignette > 0.001) {
    float2 v = (uv - 0.5) * float2(BUFFER_WIDTH * BUFFER_RCP_HEIGHT, 1.0);
    const float r = length(v) / (0.5 * sqrt(BUFFER_WIDTH * BUFFER_RCP_HEIGHT * BUFFER_WIDTH * BUFFER_RCP_HEIGHT + 1.0));
    e *= 1.0 - Vignette * smoothstep(0.45, 1.05, r);
  }
  return saturate(e);
}

technique TL_Look <
  ui_label = "Trucker Life - look";
  ui_tooltip = "Our base grade: a gentle S-curve, vibrance, a firmer black, a light sharpen and a soft vignette.";
>
{
  pass { VertexShader = TL_LookVS; PixelShader = TL_LookPS; }
}
