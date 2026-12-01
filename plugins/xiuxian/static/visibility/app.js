// 网页资源开关：只读说明页，给两条命令补复制按钮。
import { commandBox } from "../lib/tool.js";

export function mount(root) {
  root.querySelectorAll(".xn-card code.xn-cmd-text").forEach((code) => {
    const line = code.textContent.trim();
    if (line) code.replaceWith(commandBox(line));
  });
}
