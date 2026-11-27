// Trucker Life - driver fatigue (prototype, 2026-10-30)
// A tired driver sees a slightly greyer, softer road: some of the colour goes and the picture loses a little focus,
// coming and going slowly. Nothing else. The amount comes from the Trucker Life app through its ReShade add-on
// (TruckerLife.addon64); without the app or the add-on every value stays 0 and the picture is left untouched.
// Self-contained (no ReShade.fxh needed).

uniform float TL_Fatigue < source = "trucker_life"; field = "fatigue"; > = 0.0;   // 0 awake .. 1 falling asleep
uniform float TL_BlurShare < source = "trucker_life"; field = "blur"; > = 1.0;
uniform float TL_DesatShare < source = "trucker_life"; field = "desat"; > = 1.0;
uniform float TL_Timer < source = "timer"; >;

uniform float MaxBlur <
  ui_type = "slider"; ui_min = 0.0; ui_max = 4.0; ui_step = 0.1;
  ui_label = "Most blur (pixels at 1080p)";
  ui_tooltip = "How soft the picture gets when the driver is falling asleep.";
> = 2.0;

uniform float MaxDesat <
  ui_type = "slider"; ui_min = 0.0; ui_max = 1.0; ui_step = 0.05;
  ui_label = "Most colour taken away";
  ui_tooltip = "0 = the colours stay, 1 = grey when falling asleep.";
> = 0.5;

texture TL_Back : COLOR;
sampler TL_BackS { Texture = TL_Back; };

void TL_VS(in uint id : SV_VertexID, out float4 pos : SV_Position, out float2 uv : TEXCOORD)
{
  uv.x = (id == 2) ? 2.0 : 0.0;
  uv.y = (id == 1) ? 2.0 : 0.0;
  pos = float4(uv * float2(2.0, -2.0) + float2(-1.0, 1.0), 0.0, 1.0);
}

float3 tap(float2 uv) { return tex2Dlod(TL_BackS, float4(uv, 0.0, 0.0)).rgb; }

float3 TL_PS(float4 pos : SV_Position, float2 uv : TEXCOORD) : SV_Target
{
  const float3 c = tap(uv);
  const float f = saturate(TL_Fatigue);
  if (f < 0.002)
    return c;                                                  // awake: the picture as it is
  // the focus comes and goes (about 9 s), more the more tired
  const float wave = 0.7 + 0.3 * sin(TL_Timer * 0.0007);
  const float r = MaxBlur * TL_BlurShare * f * wave * (BUFFER_HEIGHT / 1080.0);
  const float2 px = float2(BUFFER_RCP_WIDTH, BUFFER_RCP_HEIGHT) * r;
  // two rings of 8 (the inner one turned half a step) and the centre counted twice: a soft, even blur
  float3 s = c * 2.0;
  [unroll] for (int i = 0; i < 8; i++) {
    const float a = i * 0.785398;
    const float2 o = float2(cos(a), sin(a));
    const float2 q = float2(cos(a + 0.392699), sin(a + 0.392699)) * 0.5;
    s += tap(uv + o * px) + tap(uv + q * px);
  }
  const float3 b = s / 18.0;
  const float l = dot(b, float3(0.2126, 0.7152, 0.0722));
  return lerp(b, l.xxx, saturate(MaxDesat * TL_DesatShare * f));
}

technique TL_Fatigue <
  ui_label = "Trucker Life - fatigue";
  ui_tooltip = "Set by the Trucker Life app: a greyer, softer picture when the driver is tired.\n"
               "Keep it last in the list (under your other effects).";
>
{
  pass
  {
    VertexShader = TL_VS;
    PixelShader = TL_PS;
  }
}
