// 機房（牆、面板、鍋爐、桌子）：光影在 Blender 算好、分三層烤進貼圖，這裡只把三層依強度疊起來，不打光。
// 三張圖存的是螢幕上看到的顏色，所以在這個顏色空間裡用濾色疊加（和定裝畫面的合成方式一樣），最後再換回線性。
shader_type spatial;
render_mode unshaded;

uniform sampler2D base_tex : filter_linear_mipmap, repeat_disable;   // 頂燈
uniform sampler2D fire_tex : filter_linear, repeat_disable;          // 爐火
uniform sampler2D moon_tex : filter_linear, repeat_disable;          // 月光（天亮時換成金色）
uniform float lamp = 1.0;
uniform float fire = 0.45;
uniform vec3 moon = vec3(1.0);

vec3 screen_blend(vec3 a, vec3 b) {
	return 1.0 - (1.0 - a) * (1.0 - b);
}

void fragment() {
	vec3 c = texture(base_tex, UV).rgb * lamp;
	c = screen_blend(c, clamp(texture(fire_tex, UV).rgb * fire, 0.0, 1.0));
	c = screen_blend(c, clamp(texture(moon_tex, UV).rgb * moon, 0.0, 1.0));
	ALBEDO = pow(clamp(c, 0.0, 1.0), vec3(2.2));
}
