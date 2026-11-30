// 背景：把 640×360 的機房畫面貼在前景鏡頭最後面的一大片板子上（零件就畫在它前面）。
// 貼上去之前的處理：疊上霧氣（吊燈的光束、月光的光柱、爐火的紅暈）、壓暗部、
// 把顏色減成一階一階加上點陣（老遊戲機的顆粒感）。零件不經過這裡，所以零件是畫面上最清楚的東西。
shader_type spatial;
render_mode unshaded, shadows_disabled;

uniform sampler2D bg_tex : filter_nearest, repeat_disable;         // 背景那一層算出來的畫面
uniform sampler2D haze_tex : filter_linear, repeat_disable;
uniform sampler2D hazefire_tex : filter_linear, repeat_disable;
uniform vec2 bg_size = vec2(640.0, 360.0);
uniform float haze = 1.0;
uniform float hazefire = 0.8;
uniform float grade = 1.22;
uniform float levels = 24.0;

const float BAYER[16] = float[16](0.0, 8.0, 2.0, 10.0, 12.0, 4.0, 14.0, 6.0, 3.0, 11.0, 1.0, 9.0, 15.0, 7.0, 13.0, 5.0);

void fragment() {
	vec2 uv = SCREEN_UV;
	// 背景畫面在 3D 的著色器裡讀到的是線性顏色，先換成螢幕上的顏色再處理。
	vec3 c = pow(texture(bg_tex, uv).rgb, vec3(1.0 / 2.2));
	c = 1.0 - (1.0 - c) * (1.0 - clamp(texture(haze_tex, uv).rgb * haze, 0.0, 1.0));
	c = 1.0 - (1.0 - c) * (1.0 - clamp(texture(hazefire_tex, uv).rgb * hazefire, 0.0, 1.0));
	c = pow(clamp(c, 0.0, 1.0), vec3(grade));
	ivec2 p = ivec2(floor(uv * bg_size));
	float t = (BAYER[(p.x & 3) + (p.y & 3) * 4] + 0.5) / 16.0;
	c = floor(c * (levels - 1.0) + t) / (levels - 1.0);
	// 這些都是螢幕上的顏色；3D 的輸出要的是線性顏色，所以換回去。
	ALBEDO = pow(c, vec3(2.2));
}
