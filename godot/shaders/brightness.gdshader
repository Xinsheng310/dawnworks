// 設定裡的亮度：整個 3D 畫面（背景加零件）調亮或調暗，介面的字不受影響。
// 用 gamma 調，暗部拉得比亮部多，手機在亮的地方也看得清楚，亮的地方又不會整片變白。
shader_type canvas_item;

uniform float gamma = 1.0;

void fragment() {
	vec4 c = texture(TEXTURE, UV);
	COLOR = vec4(pow(c.rgb, vec3(1.0 / gamma)), c.a);
}
