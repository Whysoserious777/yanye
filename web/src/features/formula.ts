import { type Directive } from "vue";
import katex from "katex";

// 只测量完整公式与整行的宽度，避免上下标或斜体外伸产生独立滚动框。
const watchers = new WeakMap<Element, ResizeObserver>();
export const vMeasure: Directive<HTMLElement> = {
  mounted(el) {
    // 公式可能嵌套在强调或上下标内，宽度仍以所在文本块为准。
    const line =
      el.closest<HTMLElement>("p,h1,h2,h3,h4,h5,h6,td,th,caption,li") ??
      el.parentElement!;
    const fit = () => {
      const math = el.querySelector<HTMLElement>(".katex");
      if (!math || line.clientWidth < 4) return;
      const available = line.clientWidth - 3;
      math.style.zoom = "1";
      // 字体在不同缩放比例下存在像素取整误差，按实际宽度校正。
      for (let i = 0; i < 3; i++) {
        const width = math.getBoundingClientRect().width;
        if (width <= available) break;
        math.style.zoom = String(
          ((Number(math.style.zoom) * available) / width) * 0.98,
        );
      }
    };
    const resize = new ResizeObserver(fit);
    resize.observe(line);
    resize.observe(el);
    watchers.set(el, resize);
    document.fonts.ready.then(() => {
      if (el.isConnected) fit();
    });
  },
  unmounted(el) {
    watchers.get(el)?.disconnect();
  },
};
export const vFormula: Directive<
  HTMLElement,
  { text: string; display?: boolean }
> = (el, { value }) => {
  try {
    if (value.text.length > 8000) throw Error();
    katex.render(value.text, el, {
      displayMode: value.display,
      trust: false,
      maxSize: 10,
      maxExpand: 500,
      throwOnError: true,
    });
  } catch {
    el.textContent = value.text;
  }
};
