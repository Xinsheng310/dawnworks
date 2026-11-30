// 零件的外框：把同一個模型沿著法線往外推一點、只畫背面，從正面看就是一圈邊。
// 用法線往外推（而不是整個放大），細長的東西（傳動軸）外框才會一樣粗。
shader_type spatial;
render_mode unshaded, cull_front;

uniform vec4 color : source_color = vec4(0.0, 0.0, 0.0, 1.0);
uniform float width = 0.03;

void vertex() {
	VERTEX += NORMAL * width;
}

void fragment() {
	ALBEDO = color.rgb;
}
