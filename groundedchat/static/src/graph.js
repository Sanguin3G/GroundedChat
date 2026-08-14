export function graphLabState() {
  return {
    scale: 1,
    offsetX: 0,
    offsetY: 0,
    panStart: null,

    init() {
      this.render();
      this.refreshHandler = () => window.setTimeout(() => this.render(), 0);
      window.addEventListener("groundedchat-after-settle", this.refreshHandler);
    },

    resetView() {
      this.scale = 1;
      this.offsetX = 0;
      this.offsetY = 0;
      this.render();
    },

    render() {
      const canvas = this.$root.querySelector(".graph-canvas");
      const payloadNode = this.$root.querySelector("#graph-lab-payload");
      const svg = canvas?.querySelector(".graph-svg");
      if (!canvas || !payloadNode || !svg) return;
      let payload;
      try { payload = JSON.parse(payloadNode.textContent || "{}"); }
      catch { return; }

      const nodes = payload.nodes || [];
      const edges = payload.edges || [];
      const positions = new Map();
      nodes.forEach((node, index) => {
        const angle = (Math.PI * 2 * index) / Math.max(nodes.length, 1);
        positions.set(node.id, {
          x: 350 + Math.cos(angle) * Math.min(250, 55 + nodes.length * 16),
          y: 175 + Math.sin(angle) * Math.min(120, 36 + nodes.length * 9),
        });
      });
      while (svg.firstChild) svg.removeChild(svg.firstChild);
      svg.setAttribute("viewBox", "0 0 700 350");
      svg.classList.remove("is-panning");
      const stage = document.createElementNS("http://www.w3.org/2000/svg", "g");
      const updateTransform = () => stage.setAttribute(
        "transform", `translate(${this.offsetX} ${this.offsetY}) scale(${this.scale})`,
      );
      updateTransform();
      const lineGroup = document.createElementNS("http://www.w3.org/2000/svg", "g");
      const nodeGroup = document.createElementNS("http://www.w3.org/2000/svg", "g");

      edges.forEach((edge) => {
        const start = positions.get(edge.source);
        const end = positions.get(edge.target);
        if (!start || !end) return;
        const line = document.createElementNS("http://www.w3.org/2000/svg", "line");
        line.setAttribute("x1", start.x);
        line.setAttribute("y1", start.y);
        line.setAttribute("x2", end.x);
        line.setAttribute("y2", end.y);
        line.classList.add("graph-edge", edge.seed ? "is-seed" : "is-expanded");
        line.addEventListener("click", () => this.showInspector({
          title: edge.relation,
          meta: `${edge.path_kind || "graph path"} - ${edge.document} - ${edge.chunk_id}`,
          body: edge.excerpt || "No excerpt was stored for this edge.",
        }));
        lineGroup.appendChild(line);
      });

      nodes.forEach((node) => {
        const point = positions.get(node.id);
        if (!point) return;
        const group = document.createElementNS("http://www.w3.org/2000/svg", "g");
        group.classList.add("graph-node", node.seed ? "is-seed" : "is-expanded");
        const circle = document.createElementNS("http://www.w3.org/2000/svg", "circle");
        circle.setAttribute("cx", point.x);
        circle.setAttribute("cy", point.y);
        circle.setAttribute("r", node.seed ? "18" : "14");
        const label = document.createElementNS("http://www.w3.org/2000/svg", "text");
        label.setAttribute("x", point.x);
        label.setAttribute("y", point.y + 30);
        label.setAttribute("text-anchor", "middle");
        label.textContent = node.label.length > 22 ? `${node.label.slice(0, 21)}…` : node.label;
        group.append(circle, label);
        group.addEventListener("click", () => this.showInspector({
          title: node.label,
          meta: `${node.type} - ${node.seed ? "vector seed" : "graph expansion"}`,
          body: Object.entries(node.properties || {}).map(([key, value]) => `${key}: ${value}`).join(" · ") || "Evidence-backed graph node.",
        }));
        nodeGroup.appendChild(group);
      });
      stage.append(lineGroup, nodeGroup);
      svg.append(stage);

      svg.onpointerdown = (event) => {
        if (event.button !== 0) return;
        this.panStart = { x: event.clientX, y: event.clientY, offsetX: this.offsetX, offsetY: this.offsetY };
        svg.setPointerCapture?.(event.pointerId);
        svg.classList.add("is-panning");
      };
      svg.onpointermove = (event) => {
        if (!this.panStart) return;
        this.offsetX = this.panStart.offsetX + (event.clientX - this.panStart.x) / 1.5;
        this.offsetY = this.panStart.offsetY + (event.clientY - this.panStart.y) / 1.5;
        updateTransform();
      };
      svg.onpointerup = (event) => {
        this.panStart = null;
        svg.releasePointerCapture?.(event.pointerId);
        svg.classList.remove("is-panning");
      };
      svg.onpointercancel = () => { this.panStart = null; svg.classList.remove("is-panning"); };
      svg.onwheel = (event) => {
        event.preventDefault();
        this.scale = Math.min(2.4, Math.max(0.65, this.scale * (event.deltaY < 0 ? 1.1 : 0.9)));
        updateTransform();
      };
      const resetButton = canvas.querySelector("[data-graph-reset]");
      if (resetButton) resetButton.onclick = () => this.resetView();
    },

    showInspector({ title, meta, body }) {
      const inspector = this.$root.querySelector("[data-graph-inspector]");
      if (!inspector) return;
      const eyebrow = document.createElement("span");
      eyebrow.className = "eyebrow";
      eyebrow.textContent = "Inspector";
      const heading = document.createElement("strong");
      heading.textContent = title;
      const metadata = document.createElement("small");
      metadata.textContent = meta;
      const excerpt = document.createElement("p");
      excerpt.textContent = body;
      inspector.replaceChildren(eyebrow, heading, metadata, excerpt);
    },
  };
}
