// DOM 小工具：建元素、查节点。所有页面模块共用。

/** 在 root 内按 id 取节点。 */
export function byId(root, id) {
  return root.querySelector("#" + id);
}

/**
 * 建元素：el("button", { class: "xn-btn", text: "复制", on: { click } }, child...)
 * attrs 里的值为 null/undefined/false 时跳过；true 写成空属性。
 */
export function el(tag, options = {}, ...children) {
  const node = document.createElement(tag);
  const { class: className, text, attrs, on, dataset } = options;
  if (className) node.className = className;
  if (text !== undefined && text !== null) node.textContent = String(text);
  for (const [name, value] of Object.entries(attrs || {})) {
    if (value === null || value === undefined || value === false) continue;
    node.setAttribute(name, value === true ? "" : String(value));
  }
  for (const [name, value] of Object.entries(dataset || {})) node.dataset[name] = String(value);
  for (const [name, handler] of Object.entries(on || {})) node.addEventListener(name, handler);
  for (const child of children.flat()) {
    if (child === null || child === undefined || child === false) continue;
    node.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return node;
}

/** 清空后放入新子节点。 */
export function fill(node, ...children) {
  node.replaceChildren();
  for (const child of children.flat()) {
    if (child === null || child === undefined || child === false) continue;
    node.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return node;
}

/** 把品级阶序（1-5）转成 .xn-grade 的修饰类。 */
export function gradeClass(order) {
  const value = Number(order);
  return value >= 1 && value <= 5 ? "xn-grade is-g" + value : "xn-grade";
}
