// 玩法说明：入场渐显与页内导航高亮。无图片、无外部依赖。
export function mount(root) {
  const links = [...root.querySelectorAll(".in-nav a")];
  const sections = links.map((link) => root.querySelector(link.getAttribute("href")));
  const reveals = [...root.querySelectorAll("[data-reveal]")];
  const observer = new IntersectionObserver(
    (entries) => {
      for (const entry of entries) {
        if (!entry.isIntersecting) continue;
        entry.target.classList.add("is-in");
        observer.unobserve(entry.target);
      }
    },
    { rootMargin: "0px 0px -12% 0px", threshold: 0.08 },
  );
  reveals.forEach((node) => observer.observe(node));
  // 渐进增强：观察器没回调时 1.2 秒后一律显示，内容不被脚本扣住。
  const fallback = setTimeout(() => reveals.forEach((node) => node.classList.add("is-in")), 1200);

  function onScroll() {
    let best = -1;
    sections.forEach((section, index) => {
      if (section && section.getBoundingClientRect().top <= 160) best = index;
    });
    links.forEach((link, index) => link.classList.toggle("is-on", index === best));
  }
  window.addEventListener("scroll", onScroll, { passive: true });
  onScroll();
  return () => {
    clearTimeout(fallback);
    observer.disconnect();
    window.removeEventListener("scroll", onScroll);
  };
}
