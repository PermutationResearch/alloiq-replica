import { bucketDisplayColor, bucketDisplayLabel } from "./thesis-buckets.js";

const number = new Intl.NumberFormat("en-US", { maximumFractionDigits: 2 });

let payload = null;
let brief = null;

init().catch((error) => {
  document.body.insertAdjacentHTML("afterbegin", `<p class="stale-banner">Homepage failed to load: ${escapeHtml(error.message)}</p>`);
});

async function init() {
  initAnomalousMatterHero();
  const briefRequest = loadJson("/data/brief.json");
  const modelTargetsRequest = loadJson("/data/model-targets.json");
  brief = await briefRequest;
  payload = payloadShellFromBrief(brief);
  wireHomeFlowNavigation();
  try {
    payload = deepMerge(payload || {}, await modelTargetsRequest);
  } catch (error) {
    console.error("Homepage model-target payload failed", error);
  }
  render();
}

async function initAnomalousMatterHero() {
  const canvas = document.querySelector(".home-hero-matter");
  const hero = canvas?.closest(".home-hero");
  if (!canvas || !hero) return;

  const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const threeUrl = "https://cdn.jsdelivr.net/npm/three@0.160.1/build/three.module.js";
  const stopFallback = renderFallbackDottedSurface(canvas, hero, reduceMotion);

  try {
    const THREE = await import(threeUrl);
    stopFallback?.();
    renderAnomalousMatterScene(THREE, canvas, hero, reduceMotion);
  } catch (error) {
    console.error("Hero anomalous matter failed", error);
  }
}

function renderAnomalousMatterScene(THREE, canvas, hero, reduceMotion) {
  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(75, 1, 0.1, 1000);
  camera.position.z = 3;

  const renderer = new THREE.WebGLRenderer({
    antialias: true,
    alpha: true,
    canvas,
  });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
  renderer.setClearColor(0x000000, 0);
  canvas.dataset.engine = "three-anomalous-matter";

  const geometry = new THREE.IcosahedronGeometry(1.28, 64);
  const material = new THREE.ShaderMaterial({
    uniforms: {
      time: { value: 0 },
      pointLightPosition: { value: new THREE.Vector3(1.95, 0.42, 5.2) },
      color: { value: new THREE.Color(0x4fb8d8) },
    },
    vertexShader: `
      uniform float time;
      varying vec3 vNormal;
      varying vec3 vPosition;

      vec3 mod289(vec3 x) { return x - floor(x * (1.0 / 289.0)) * 289.0; }
      vec4 mod289(vec4 x) { return x - floor(x * (1.0 / 289.0)) * 289.0; }
      vec4 permute(vec4 x) { return mod289(((x * 34.0) + 1.0) * x); }
      vec4 taylorInvSqrt(vec4 r) { return 1.79284291400159 - 0.85373472095314 * r; }
      float snoise(vec3 v) {
        const vec2 C = vec2(1.0 / 6.0, 1.0 / 3.0);
        const vec4 D = vec4(0.0, 0.5, 1.0, 2.0);
        vec3 i = floor(v + dot(v, C.yyy));
        vec3 x0 = v - i + dot(i, C.xxx);
        vec3 g = step(x0.yzx, x0.xyz);
        vec3 l = 1.0 - g;
        vec3 i1 = min(g.xyz, l.zxy);
        vec3 i2 = max(g.xyz, l.zxy);
        vec3 x1 = x0 - i1 + C.xxx;
        vec3 x2 = x0 - i2 + C.yyy;
        vec3 x3 = x0 - D.yyy;
        i = mod289(i);
        vec4 p = permute(permute(permute(
          i.z + vec4(0.0, i1.z, i2.z, 1.0))
          + i.y + vec4(0.0, i1.y, i2.y, 1.0))
          + i.x + vec4(0.0, i1.x, i2.x, 1.0));
        float n_ = 0.142857142857;
        vec3 ns = n_ * D.wyz - D.xzx;
        vec4 j = p - 49.0 * floor(p * ns.z * ns.z);
        vec4 x_ = floor(j * ns.z);
        vec4 y_ = floor(j - 7.0 * x_);
        vec4 x = x_ * ns.x + ns.yyyy;
        vec4 y = y_ * ns.x + ns.yyyy;
        vec4 h = 1.0 - abs(x) - abs(y);
        vec4 b0 = vec4(x.xy, y.xy);
        vec4 b1 = vec4(x.zw, y.zw);
        vec4 s0 = floor(b0) * 2.0 + 1.0;
        vec4 s1 = floor(b1) * 2.0 + 1.0;
        vec4 sh = -step(h, vec4(0.0));
        vec4 a0 = b0.xzyw + s0.xzyw * sh.xxyy;
        vec4 a1 = b1.xzyw + s1.xzyw * sh.zzww;
        vec3 p0 = vec3(a0.xy, h.x);
        vec3 p1 = vec3(a0.zw, h.y);
        vec3 p2 = vec3(a1.xy, h.z);
        vec3 p3 = vec3(a1.zw, h.w);
        vec4 norm = taylorInvSqrt(vec4(dot(p0, p0), dot(p1, p1), dot(p2, p2), dot(p3, p3)));
        p0 *= norm.x;
        p1 *= norm.y;
        p2 *= norm.z;
        p3 *= norm.w;
        vec4 m = max(0.6 - vec4(dot(x0, x0), dot(x1, x1), dot(x2, x2), dot(x3, x3)), 0.0);
        m = m * m;
        return 42.0 * dot(m * m, vec4(dot(p0, x0), dot(p1, x1), dot(p2, x2), dot(p3, x3)));
      }

      void main() {
        vNormal = normal;
        vPosition = position;
        float displacement = snoise(position * 2.0 + time * 0.5) * 0.2;
        vec3 newPosition = position + normal * displacement;
        gl_Position = projectionMatrix * modelViewMatrix * vec4(newPosition, 1.0);
      }
    `,
    fragmentShader: `
      uniform vec3 color;
      uniform vec3 pointLightPosition;
      varying vec3 vNormal;
      varying vec3 vPosition;

      void main() {
        vec3 normal = normalize(vNormal);
        vec3 lightDir = normalize(pointLightPosition - vPosition);
        float diffuse = max(dot(normal, lightDir), 0.0);
        float fresnel = 1.0 - dot(normal, vec3(0.0, 0.0, 1.0));
        fresnel = pow(fresnel, 2.0);
        vec3 finalColor = color * (diffuse * 0.38) + color * fresnel * 0.72;
        gl_FragColor = vec4(finalColor, 0.82);
      }
    `,
    wireframe: true,
    transparent: true,
  });

  const mesh = new THREE.Mesh(geometry, material);
  mesh.position.set(1.1, -0.55, 0);
  mesh.scale.setScalar(1.55);
  scene.add(mesh);

  const pointLight = new THREE.PointLight(0xd8f7ff, 0.68, 100);
  pointLight.position.set(1.95, 0.42, 5.2);
  scene.add(pointLight);

  let frameId = 0;

  const resize = () => {
    const rect = hero.getBoundingClientRect();
    const width = Math.max(320, Math.round(rect.width));
    const height = Math.max(420, Math.round(rect.height));
    renderer.setSize(width, height, false);
    camera.aspect = width / height;
    camera.updateProjectionMatrix();
  };

  const animate = (time = 0) => {
    material.uniforms.time.value = time * 0.0003;
    if (!reduceMotion) {
      mesh.rotation.y += 0.0007;
      mesh.rotation.x += 0.00025;
    }
    renderer.render(scene, camera);
    if (!reduceMotion) frameId = window.requestAnimationFrame(animate);
  };

  const handleMouseMove = (event) => {
    const rect = hero.getBoundingClientRect();
    const x = ((event.clientX - rect.left) / rect.width) * 2 - 1;
    const y = -((event.clientY - rect.top) / rect.height) * 2 + 1;
    const vector = new THREE.Vector3(x, y, 0.5).unproject(camera);
    const direction = vector.sub(camera.position).normalize();
    const distance = -camera.position.z / direction.z;
    const position = camera.position.clone().add(direction.multiplyScalar(distance));
    position.x = Math.max(1.1, position.x + 1.05);
    position.y = position.y * 0.45 + 0.12;
    position.z = 5.2;
    pointLight.position.copy(position);
    material.uniforms.pointLightPosition.value = position;
  };

  resize();
  animate();
  window.addEventListener("resize", resize, { passive: true });
  window.addEventListener("mousemove", handleMouseMove, { passive: true });
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) {
      window.cancelAnimationFrame(frameId);
    } else if (!reduceMotion) {
      frameId = window.requestAnimationFrame(animate);
    }
  });
}

async function initHeroDots() {
  const canvas = document.querySelector(".home-hero-dots");
  const hero = canvas?.closest(".home-hero");
  if (!canvas || !hero) return;

  const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const threeUrl = "https://cdn.jsdelivr.net/npm/three@0.160.1/build/three.module.js";

  try {
    const THREE = await import(threeUrl);
    renderThreeDottedSurface(THREE, canvas, hero, reduceMotion);
  } catch (error) {
    console.error("Hero dotted surface failed", error);
    renderFallbackDottedSurface(canvas, hero);
  }
}

function renderThreeDottedSurface(THREE, canvas, hero, reduceMotion) {
  const scene = new THREE.Scene();
  scene.fog = new THREE.Fog(0xffffff, 2000, 10000);

  const camera = new THREE.PerspectiveCamera(60, 1, 1, 10000);
  camera.position.set(0, 355, 1220);

  const renderer = new THREE.WebGLRenderer({
    alpha: true,
    antialias: true,
    canvas,
  });
  renderer.setClearColor(scene.fog.color, 0);
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));

  const separation = 150;
  const amountX = 40;
  const amountY = 60;
  const positions = [];
  const colors = [];
  const geometry = new THREE.BufferGeometry();

  for (let ix = 0; ix < amountX; ix += 1) {
    for (let iy = 0; iy < amountY; iy += 1) {
      positions.push(
        ix * separation - (amountX * separation) / 2,
        0,
        iy * separation - (amountY * separation) / 2,
      );
      colors.push(0.78, 0.78, 0.76);
    }
  }

  geometry.setAttribute("position", new THREE.Float32BufferAttribute(positions, 3));
  geometry.setAttribute("color", new THREE.Float32BufferAttribute(colors, 3));

  const material = new THREE.PointsMaterial({
    size: 8,
    vertexColors: true,
    transparent: true,
    opacity: 0.78,
    sizeAttenuation: true,
    depthWrite: false,
  });

  const points = new THREE.Points(geometry, material);
  points.position.set(0, -120, -420);
  points.rotation.x = -0.06;
  scene.add(points);

  let animationId = 0;
  let count = 0;

  const resize = () => {
    const rect = hero.getBoundingClientRect();
    const width = Math.max(320, Math.round(rect.width));
    const height = Math.max(420, Math.round(rect.height));
    renderer.setSize(width, height, false);
    camera.aspect = width / height;
    camera.updateProjectionMatrix();
  };

  const animate = () => {
    const positionAttribute = geometry.attributes.position;
    const positionArray = positionAttribute.array;
    let index = 0;

    for (let ix = 0; ix < amountX; ix += 1) {
      for (let iy = 0; iy < amountY; iy += 1) {
        const offset = index * 3;
        positionArray[offset + 1] =
          Math.sin((ix + count) * 0.3) * 50 +
          Math.sin((iy + count) * 0.5) * 50;
        index += 1;
      }
    }

    positionAttribute.needsUpdate = true;
    renderer.render(scene, camera);
    count += reduceMotion ? 0 : 0.1;
    if (!reduceMotion) animationId = window.requestAnimationFrame(animate);
  };

  resize();
  animate();
  window.addEventListener("resize", resize, { passive: true });
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) {
      window.cancelAnimationFrame(animationId);
    } else if (!reduceMotion) {
      animationId = window.requestAnimationFrame(animate);
    }
  });
}

function renderFallbackDottedSurface(canvas, hero, reduceMotion = false) {
  const context = canvas.getContext("2d", { alpha: true });
  if (!context) return;
  canvas.dataset.engine = "canvas-anomalous-matter";

  let animationId = 0;
  let width = 0;
  let height = 0;
  let ratio = 1;
  let stopped = false;
  const startedAt = performance.now();

  const resize = () => {
    const rect = hero.getBoundingClientRect();
    ratio = Math.min(window.devicePixelRatio || 1, 2);
    width = Math.max(320, Math.round(rect.width));
    height = Math.max(420, Math.round(rect.height));
    canvas.width = Math.round(width * ratio);
    canvas.height = Math.round(height * ratio);
    canvas.style.width = `${width}px`;
    canvas.style.height = `${height}px`;
    context.setTransform(ratio, 0, 0, ratio, 0, 0);
  };

  const draw = () => {
    if (stopped) return;
    const elapsed = reduceMotion ? 0 : (performance.now() - startedAt) / 1000;
    context.clearRect(0, 0, width, height);
    const bg = context.createLinearGradient(0, 0, width, height);
    bg.addColorStop(0, "rgba(0, 0, 0, 0)");
    bg.addColorStop(0.36, "rgba(6, 14, 26, 0.18)");
    bg.addColorStop(1, "rgba(13, 38, 58, 0.4)");
    context.fillStyle = bg;
    context.fillRect(0, 0, width, height);

    context.save();
    context.globalCompositeOperation = "screen";

    const cx = width * 0.72 + Math.sin(elapsed * 0.32) * width * 0.018;
    const cy = height * 0.42 + Math.cos(elapsed * 0.27) * height * 0.018;
    const radius = Math.min(width, height) * 0.36;
    const orb = context.createRadialGradient(cx, cy, radius * 0.08, cx, cy, radius);
    orb.addColorStop(0, "rgba(126, 220, 255, 0.42)");
    orb.addColorStop(0.34, "rgba(64, 150, 255, 0.2)");
    orb.addColorStop(0.68, "rgba(20, 80, 120, 0.08)");
    orb.addColorStop(1, "rgba(0, 0, 0, 0)");
    context.fillStyle = orb;
    context.beginPath();
    context.arc(cx, cy, radius, 0, Math.PI * 2);
    context.fill();

    context.strokeStyle = "rgba(209, 246, 255, 0.34)";
    context.lineWidth = Math.max(0.8, width / 1200);
    for (let i = 0; i < 9; i += 1) {
      const wobble = Math.sin(elapsed * 0.42 + i) * 0.08;
      context.beginPath();
      context.ellipse(
        cx,
        cy,
        radius * (0.48 + i * 0.05),
        radius * (0.16 + i * 0.018),
        -0.42 + wobble,
        0,
        Math.PI * 2,
      );
      context.stroke();
    }

    const latitudeCount = 15;
    const longitudeCount = 28;
    context.fillStyle = "rgba(238, 248, 252, 0.42)";
    for (let lat = 1; lat < latitudeCount; lat += 1) {
      const theta = (lat / latitudeCount) * Math.PI;
      const ringY = Math.cos(theta) * radius * 0.56;
      const ringRadius = Math.sin(theta) * radius * 0.72;
      for (let lon = 0; lon < longitudeCount; lon += 1) {
        const phi = (lon / longitudeCount) * Math.PI * 2 + elapsed * 0.12;
        const depth = Math.sin(phi);
        if (depth < -0.68) continue;
        const pointX = cx + Math.cos(phi) * ringRadius;
        const pointY = cy + ringY + depth * radius * 0.08;
        const alpha = 0.12 + Math.max(0, depth) * 0.3 + Math.sin(theta) * 0.08;
        context.fillStyle = `rgba(238, 248, 252, ${alpha})`;
        context.beginPath();
        context.arc(pointX, pointY, 0.75 + Math.max(0, depth) * 1.25, 0, Math.PI * 2);
        context.fill();
      }
    }

    context.restore();
    if (!reduceMotion) animationId = window.requestAnimationFrame(draw);
  };

  resize();
  draw();
  window.addEventListener("resize", resize, { passive: true });
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) {
      window.cancelAnimationFrame(animationId);
    } else if (!reduceMotion && !stopped) {
      animationId = window.requestAnimationFrame(draw);
    }
  });

  return () => {
    stopped = true;
    window.cancelAnimationFrame(animationId);
    context.clearRect(0, 0, width, height);
  };
}

function initHeroAnimation() {
  if (!document.querySelector("[data-us-project]")) return;

  const existing = document.querySelector("script[data-home-unicorn]");
  if (existing) {
    if (window.UnicornStudio) {
      initializeUnicornStudio();
    } else {
      existing.addEventListener("load", initializeUnicornStudio, { once: true });
    }
    return;
  }

  const script = document.createElement("script");
  script.src = "https://cdn.jsdelivr.net/gh/hiunicornstudio/unicornstudio.js@v1.4.33/dist/unicornStudio.umd.js";
  script.async = true;
  script.dataset.homeUnicorn = "true";
  script.addEventListener("load", initializeUnicornStudio, { once: true });
  document.head.appendChild(script);
}

function initializeUnicornStudio() {
  if (!window.UnicornStudio || window.UnicornStudio.isInitialized) return;
  window.UnicornStudio.init();
  window.UnicornStudio.isInitialized = true;
}

async function loadJson(path) {
  const response = await fetch(`${path}?ts=${Date.now()}`, { cache: "no-store" });
  if (!response.ok) throw new Error(`HTTP ${response.status}`);
  return response.json();
}

function payloadShellFromBrief(data = {}) {
  const stack = data.decision_stack || {};
  return {
    as_of: data.as_of,
    session: data.session,
    site: data.site || {},
    macro: data.macro || {},
    product: { name: "THELMA" },
    portfolio_benchmark: {
      action_queue: stack.lead_trade ? [stack.lead_trade] : [],
      horizon_returns: stack.horizon_returns || [],
      benchmarks: stack.benchmarks || [],
    },
  };
}

function deepMerge(base, patch) {
  if (!patch || typeof patch !== "object" || Array.isArray(patch)) return patch;
  const out = { ...(base && typeof base === "object" && !Array.isArray(base) ? base : {}) };
  Object.entries(patch).forEach(([key, value]) => {
    if (value && typeof value === "object" && !Array.isArray(value) && out[key] && typeof out[key] === "object" && !Array.isArray(out[key])) {
      out[key] = deepMerge(out[key], value);
    } else {
      out[key] = value;
    }
  });
  return out;
}

function wireHomeFlowNavigation() {
  document.querySelectorAll(".home-flow a").forEach((link) => {
    if (link.dataset.wired === "1") return;
    link.dataset.wired = "1";
    link.addEventListener("click", (event) => {
      if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey || link.target) return;
      event.preventDefault();
      document.body.classList.add("page-leaving");
      window.setTimeout(() => {
        window.location.href = link.href;
      }, window.matchMedia("(prefers-reduced-motion: reduce)").matches ? 0 : 140);
    });
  });
}

function render() {
  const asOf = payload.as_of || "";
  document.title = asOf ? `THELMA - AI Markets Portfolio ${asOf}` : "THELMA - AI Markets Portfolio";
  document.getElementById("homeDate").textContent = asOf ? `Snapshot ${asOf}` : "Public snapshot";
  renderSnapshot();
  renderPerformance();
  renderTopTrade();
  renderFreshness();
  renderTopWeights();
  renderBucketMix();
}

function renderSnapshot() {
  const symbols = sortedModelSymbols();
  const top = symbols[0];
  const count = symbols.length || 0;
  document.getElementById("homeSnapshot").textContent = `${count} symbols`;
  const snapshot = document.querySelector("#homeSnapshot + small");
  if (snapshot) {
    snapshot.textContent = top ? `Largest model weight: ${top.symbol} ${formatWeight(top.weight)}` : "Model weights";
  }
}

function renderPerformance() {
  const attribution = payload.risk_model?.attribution || {};
  const title = document.getElementById("homePerformance");
  const detail = document.getElementById("homePerformanceDetail");
  if (!title || !detail) return;
  const benchmarkReturn = horizonFor("3M") || horizonFor("YTD") || (payload.portfolio_benchmark?.horizon_returns || [])[0];
  if (attribution.actual_return_pct == null) {
    title.textContent = benchmarkReturn ? formatPct(benchmarkReturn.portfolio_return) : "n/a";
    detail.textContent = benchmarkReturn
      ? `${benchmarkReturn.label || benchmarkReturn.key || "Latest"} current-weight proxy`
      : "No return attribution in this snapshot.";
    return;
  }
  title.textContent = `${attribution.horizon_label || attribution.horizon || "Model"} ${formatPct(attribution.actual_return_pct)}`;
  detail.textContent = [
    attribution.factor_contribution_pct == null ? "" : `factor ${formatPct(attribution.factor_contribution_pct)}`,
    attribution.residual_contribution_pct == null ? "" : `residual ${formatPct(attribution.residual_contribution_pct)}`,
    "model-book attribution",
  ].filter(Boolean).join(" | ");
}

function renderTopTrade() {
  const trade = (payload.portfolio_benchmark?.action_queue || [])[0];
  const title = document.getElementById("homeTopTrade");
  const detail = document.getElementById("homeTopTradeDetail");
  if (!trade) {
    const target = sortedModelSymbols()[0];
    title.textContent = target ? `${target.symbol} ${formatWeight(target.weight)}` : "No target";
    detail.textContent = target ? "Largest model weight" : "No model weight in the current feed.";
    return;
  }
  title.textContent = trade.symbol || "Trade";
  detail.textContent = tradeLabel(trade);
}

function renderFreshness() {
  const builtAt = payload.site?.built_at || "";
  const status = payload.site?.stale_status || {};
  const builtDate = builtAt ? new Date(builtAt) : null;
  const fresh = builtDate && !status.is_stale_at_build;
  document.getElementById("homeFreshness").textContent = fresh ? "Fresh" : "Check run";
  document.getElementById("homeFreshnessDetail").textContent = builtDate
    ? `Built ${builtDate.toLocaleString([], { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" })}`
    : "Missing build timestamp";
}

function renderTopWeights() {
  const rows = sortedModelSymbols().slice(0, 10);
  document.getElementById("homeTopWeights").innerHTML = rows.length
    ? rows.map((row) => weightBar(row.symbol, row.weight, row.bucket)).join("")
    : empty("No model portfolio weights available.");
}

function renderBucketMix() {
  const rows = sortedModelBuckets();
  document.getElementById("homeBucketMix").innerHTML = rows.length
    ? rows.map((row) => weightBar(homeBucketLabel(row.bucket), row.weight, row.bucket)).join("")
    : empty("No model thesis bucket weights available.");
}

function sortedSymbols() {
  return [...(payload?.portfolio?.by_symbol || [])].sort((a, b) => Number(b.weight || 0) - Number(a.weight || 0));
}

function sortedModelSymbols() {
  const rows = payload?.model_targets?.rows || payload?.research_alpha?.model_targets?.rows || [];
  return rows
    .filter((row) => Number(row.model_target_weight || 0) > 0.0005)
    .map((row) => ({ ...row, weight: Number(row.model_target_weight || 0) }))
    .sort((a, b) => Number(b.weight || 0) - Number(a.weight || 0));
}

function sortedModelBuckets() {
  const buckets = new Map();
  sortedModelSymbols().forEach((row) => {
    const bucket = row.bucket || "unmapped";
    buckets.set(bucket, (buckets.get(bucket) || 0) + Number(row.weight || 0));
  });
  return [...buckets.entries()]
    .map(([bucket, weight]) => ({ bucket, weight }))
    .sort((a, b) => Number(b.weight || 0) - Number(a.weight || 0));
}

function horizonFor(label) {
  const target = String(label || "").toLowerCase();
  return (payload?.portfolio_benchmark?.horizon_returns || []).find((row) => (
    String(row.label || "").toLowerCase() === target || String(row.key || "").toLowerCase() === target
  ));
}

function tradeLabel(trade) {
  const delta = Number(trade.recommended_delta_weight || 0);
  if (delta > 0) return `Add ${formatAbsWeight(delta)}`;
  if (delta < 0) return `Trim ${formatAbsWeight(delta)}`;
  return `Hold at ${formatWeight(trade.portfolio_weight)}`;
}

function weightBar(label, weight, bucket) {
  return `
    <div class="bar-row">
      <strong>${escapeHtml(label)}</strong>
      <div class="bar-track"><div class="bar-fill" style="width:${barWidth(weight)}%;background:${bucketDisplayColor(bucket, payload)}"></div></div>
      <div class="metric">${escapeHtml(formatWeight(weight))}</div>
    </div>
  `;
}

function barWidth(weight) {
  return Math.max(2, Math.min(100, Number(weight || 0) * 100));
}

function formatWeight(value) {
  if (value == null || Number.isNaN(Number(value))) return "n/a";
  return `${number.format(Number(value) * 100)}%`;
}

function formatAbsWeight(value) {
  return formatWeight(Math.abs(Number(value || 0)));
}

function formatPct(value) {
  if (value == null || Number.isNaN(Number(value))) return "n/a";
  return `${Number(value) >= 0 ? "+" : ""}${number.format(Number(value))}%`;
}

function labelize(value) {
  return bucketDisplayLabel(value, payload);
}

function homeBucketLabel(value) {
  const full = bucketDisplayLabel(value, payload);
  const compact = {
    "AI Platforms & Hyperscalers": "Platforms",
    "AI Utilities & Power Generation": "Power",
    "AI Datacenter & Neocloud": "Datacenter",
    "Semis & AI Hardware": "Semis",
    "AI Software & Security": "Software",
  };
  return compact[full] || full.replace(/^AI\s+/i, "");
}

function empty(message) {
  return `<div class="empty">${escapeHtml(message)}</div>`;
}

function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#039;");
}
