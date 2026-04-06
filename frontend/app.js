(() => {
  const state = {
    maps: [],
    selectedMapId: null,
    selectedMap: null,
    simulationId: null,
    ws: null,
    pingTimer: null,
    vehicleSprites: new Map(),
    laneCount: 3,
    latestSegments: [],
    simTime: 0,
    throughput: 0,
    meanReward: 0,
    collisions: 0,
    nearMiss: 0,
    routeLengthM: 2200,
    viewWindowStart: 0,
    viewWindowSpan: 900,
    projectVehicle: null,
  };

  const ui = {};
  const renderer = {
    app: null,
    roadLayer: null,
    vehicleLayer: null,
  };

  window.addEventListener("DOMContentLoaded", init);

  async function init() {
    bindUi();
    await initPixi();
    await loadMaps();
    hookControls();
    setLabels();
    await createSimulation();
    await postControl({ command: "play" });
  }

  function bindUi() {
    ui.canvas = document.getElementById("sim-canvas");
    ui.mapSelect = document.getElementById("map-select");
    ui.layoutType = document.getElementById("map-layout-type");
    ui.start = document.getElementById("btn-start");
    ui.pause = document.getElementById("btn-pause");
    ui.reset = document.getElementById("btn-reset");
    ui.inflow = document.getElementById("slider-inflow");
    ui.onramp = document.getElementById("slider-onramp");
    ui.truck = document.getElementById("slider-truck");
    ui.timewarp = document.getElementById("slider-timewarp");
    ui.vmax = document.getElementById("slider-vmax");
    ui.accel = document.getElementById("slider-accel");
    ui.brake = document.getElementById("slider-brake");
    ui.politeness = document.getElementById("slider-politeness");
    ui.lcThreshold = document.getElementById("slider-lc-threshold");
    ui.learning = document.getElementById("toggle-learning");

    ui.clock = document.getElementById("clock-value");
    ui.flow = document.getElementById("kpi-flow");
    ui.speed = document.getElementById("kpi-speed");
    ui.density = document.getElementById("kpi-density");
    ui.collision = document.getElementById("incident-collision");
    ui.nearMiss = document.getElementById("incident-nearmiss");
    ui.throughput = document.getElementById("incident-throughput");
    ui.reward = document.getElementById("training-reward");

    ui.labelInflow = document.getElementById("label-inflow");
    ui.labelOnramp = document.getElementById("label-onramp");
    ui.labelTruck = document.getElementById("label-truck");
    ui.labelTimewarp = document.getElementById("label-timewarp");
    ui.labelVmax = document.getElementById("label-vmax");
    ui.labelAccel = document.getElementById("label-accel");
    ui.labelBrake = document.getElementById("label-brake");
    ui.labelPoliteness = document.getElementById("label-politeness");
    ui.labelLcThreshold = document.getElementById("label-lc-threshold");
  }

  async function initPixi() {
    const options = {
      resizeTo: ui.canvas,
      antialias: true,
      autoDensity: true,
      backgroundAlpha: 0,
    };
    if (typeof PIXI.Application.prototype.init === "function") {
      renderer.app = new PIXI.Application();
      await renderer.app.init(options);
    } else {
      renderer.app = new PIXI.Application(options);
    }
    ui.canvas.appendChild(renderer.app.canvas || renderer.app.view);

    renderer.roadLayer = new PIXI.Container();
    renderer.vehicleLayer = new PIXI.Container();
    renderer.app.stage.addChild(renderer.roadLayer);
    renderer.app.stage.addChild(renderer.vehicleLayer);

    renderer.app.ticker.add(() => {
      for (const sprite of state.vehicleSprites.values()) {
        sprite.x += (sprite.targetX - sprite.x) * 0.28;
        sprite.y += (sprite.targetY - sprite.y) * 0.28;
      }
    });

    window.addEventListener("resize", () => {
      drawRoad();
    });
  }

  async function loadMaps() {
    const res = await fetch("/api/maps");
    const maps = await res.json();
    state.maps = maps;
    ui.mapSelect.innerHTML = "";
    for (const scenario of maps) {
      const option = document.createElement("option");
      option.value = scenario.id;
      option.textContent = scenario.name;
      ui.mapSelect.appendChild(option);
    }
    if (maps.length > 0) {
      setSelectedMap(maps[0].id);
    }
  }

  function setSelectedMap(mapId) {
    state.selectedMapId = mapId;
    state.selectedMap = state.maps.find((m) => m.id === mapId) ?? null;
    state.laneCount = state.selectedMap?.topology?.lanes ?? 3;
    state.routeLengthM = state.selectedMap?.topology?.length_m ?? 2200;
    state.viewWindowStart = 0;
    state.viewWindowSpan = Math.max(700, Math.min(1400, state.routeLengthM * 0.45));

    if (state.selectedMap) {
      if (state.selectedMap.spawn_profile?.inflow_vph != null) ui.inflow.value = state.selectedMap.spawn_profile.inflow_vph;
      if (state.selectedMap.spawn_profile?.onramp_vph != null) ui.onramp.value = state.selectedMap.spawn_profile.onramp_vph;
      if (state.selectedMap.spawn_profile?.truck_percent != null) ui.truck.value = state.selectedMap.spawn_profile.truck_percent;
      if (state.selectedMap.speed_limits?.mainline_kmh != null) ui.vmax.value = state.selectedMap.speed_limits.mainline_kmh;
    }
    if (ui.layoutType) {
      ui.layoutType.textContent = state.selectedMap?.topology?.type ?? "corridor";
    }

    setLabels();
    drawRoad();
  }

  function hookControls() {
    const sendUpdateDebounced = debounce(sendParamUpdate, 200);

    ui.mapSelect.addEventListener("change", async (event) => {
      setSelectedMap(event.target.value);
      await createSimulation();
      await postControl({ command: "play" });
    });

    ui.start.addEventListener("click", async () => {
      if (!state.simulationId) {
        await createSimulation();
      }
      await postControl({ command: "play" });
    });

    ui.pause.addEventListener("click", async () => {
      if (!state.simulationId) return;
      await postControl({ command: "pause" });
    });

    ui.reset.addEventListener("click", async () => {
      if (!state.simulationId) {
        await createSimulation();
      } else {
        await postControl({ command: "reset" });
      }
      await postControl({ command: "play" });
      clearVehicleSprites();
    });

    ui.timewarp.addEventListener("input", async () => {
      setLabels();
      if (!state.simulationId) return;
      await postControl({ command: "timewarp", value: Number(ui.timewarp.value) });
    });

    const parameterInputs = [
      ui.inflow,
      ui.onramp,
      ui.truck,
      ui.vmax,
      ui.accel,
      ui.brake,
      ui.politeness,
      ui.lcThreshold,
      ui.learning,
    ];

    parameterInputs.forEach((el) => {
      el.addEventListener("input", () => {
        setLabels();
        sendUpdateDebounced();
      });
    });
  }

  async function createSimulation() {
    if (state.simulationId) {
      await postControl({ command: "pause" });
    }
    closeSocket();
    clearVehicleSprites();
    resetRuntimeStats();

    const payload = {
      map_id: state.selectedMapId,
      seed: 42,
      vehicle_profile: getVehicleProfilePayload(),
      learning_config: {
        enabled: ui.learning.checked,
        backend: "rllib",
        update_batch_size: 2048,
      },
    };

    const res = await fetch("/api/simulations", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const data = await res.json();
    state.simulationId = data.simulation_id;
    connectSocket(state.simulationId);
  }

  async function sendParamUpdate() {
    if (!state.simulationId) return;
    await postControl({
      command: "update_params",
      params: {
        inflow_vph: Number(ui.inflow.value),
        onramp_vph: Number(ui.onramp.value),
        truck_percent: Number(ui.truck.value),
        max_speed_kmh: Number(ui.vmax.value),
        max_accel_mps2: Number(ui.accel.value),
        max_brake_mps2: Number(ui.brake.value),
        learning_enabled: ui.learning.checked,
      },
    });
  }

  async function postControl(payload) {
    if (!state.simulationId) return;
    await fetch(`/api/simulations/${state.simulationId}/control`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
  }

  function connectSocket(simulationId) {
    const protocol = location.protocol === "https:" ? "wss" : "ws";
    const ws = new WebSocket(`${protocol}://${location.host}/ws/simulations/${simulationId}`);
    state.ws = ws;

    ws.addEventListener("open", () => {
      if (state.pingTimer) clearInterval(state.pingTimer);
      state.pingTimer = setInterval(() => {
        if (state.ws && state.ws.readyState === WebSocket.OPEN) {
          state.ws.send("ping");
        }
      }, 2000);
    });

    ws.addEventListener("message", (event) => {
      const payload = JSON.parse(event.data);
      handleStreamEvent(payload);
    });

    ws.addEventListener("close", () => {
      if (state.pingTimer) {
        clearInterval(state.pingTimer);
        state.pingTimer = null;
      }
    });
  }

  function closeSocket() {
    if (state.ws) {
      state.ws.close();
      state.ws = null;
    }
    if (state.pingTimer) {
      clearInterval(state.pingTimer);
      state.pingTimer = null;
    }
    state.simulationId = null;
  }

  function handleStreamEvent(payload) {
    if (payload.type === "TickFrame") {
      state.simTime = payload.sim_time_s;
      state.throughput = payload.throughput;
      ui.clock.textContent = `${payload.sim_time_s.toFixed(1)} s`;
      ui.throughput.textContent = String(payload.throughput);
    }
    if (payload.type === "VehicleDelta") {
      renderVehicles(payload.vehicles || []);
    }
    if (payload.type === "SegmentMetrics") {
      state.latestSegments = payload.segments || [];
      const kpi = summarizeSegments(state.latestSegments);
      ui.flow.textContent = `${Math.round(kpi.flow)} veh/h`;
      ui.speed.textContent = `${Math.round(kpi.speed)} km/h`;
      ui.density.textContent = `${Math.round(kpi.density)} veh/km`;
    }
    if (payload.type === "TrainingStats") {
      state.meanReward = payload.mean_reward ?? 0;
      ui.reward.textContent = Number(state.meanReward).toFixed(2);
    }
    if (payload.type === "IncidentEvent") {
      state.collisions = payload.collision_count ?? 0;
      state.nearMiss = payload.near_miss_count ?? 0;
      ui.collision.textContent = String(state.collisions);
      ui.nearMiss.textContent = String(state.nearMiss);
    }
  }

  function summarizeSegments(segments) {
    if (!segments.length) {
      return { flow: 0, speed: 0, density: 0 };
    }
    const sums = segments.reduce(
      (acc, cur) => {
        acc.flow += cur.flow_veh_h;
        acc.speed += cur.speed_kmh;
        acc.density += cur.density_veh_km;
        return acc;
      },
      { flow: 0, speed: 0, density: 0 },
    );
    return {
      flow: sums.flow / segments.length,
      speed: sums.speed / segments.length,
      density: sums.density / segments.length,
    };
  }

  function drawRoad() {
    if (!renderer.roadLayer) return;
    renderer.roadLayer.removeChildren();

    let topologyType = state.selectedMap?.topology?.type ?? "corridor";
    if (!state.selectedMap?.topology?.type) {
      if (state.selectedMapId === "roundabout") topologyType = "roundabout";
      if (state.selectedMapId === "signalized_intersection") topologyType = "intersection";
      if (state.selectedMapId === "weaving_section") topologyType = "weaving";
      if (state.selectedMapId === "on_ramp_metering") topologyType = "onramp";
    }

    if (topologyType === "roundabout") {
      drawRoundaboutLayout();
      state.projectVehicle = projectRoundaboutVehicle;
      return;
    }
    if (topologyType === "intersection") {
      drawIntersectionLayout();
      state.projectVehicle = projectIntersectionVehicle;
      return;
    }
    if (topologyType === "weaving") {
      drawWeavingLayout();
      state.projectVehicle = projectWeavingVehicle;
      return;
    }
    if (topologyType === "onramp" || state.selectedMapId === "on_ramp_metering") {
      drawOnRampLayout();
      state.projectVehicle = projectOnRampVehicle;
      return;
    }
    drawCorridorLayout();
    state.projectVehicle = projectCorridorVehicle;
  }

  function renderVehicles(vehicles) {
    updateViewWindow(vehicles);

    const seen = new Set();
    for (const vehicle of vehicles) {
      seen.add(vehicle.vehicle_id);
      let sprite = state.vehicleSprites.get(vehicle.vehicle_id);
      if (!sprite) {
        sprite = makeVehicleSprite(vehicle.is_truck);
        renderer.vehicleLayer.addChild(sprite);
        state.vehicleSprites.set(vehicle.vehicle_id, sprite);
      }
      const projector = state.projectVehicle || projectCorridorVehicle;
      const projected = projector(vehicle);
      sprite.targetX = projected.x;
      sprite.targetY = projected.y;
      sprite.rotation = projected.heading;
    }

    for (const [vehicleId, sprite] of state.vehicleSprites.entries()) {
      if (!seen.has(vehicleId)) {
        renderer.vehicleLayer.removeChild(sprite);
        state.vehicleSprites.delete(vehicleId);
      }
    }
  }

  function makeVehicleSprite(isTruck) {
    const graphics = new PIXI.Graphics();
    const bodyColor = isTruck ? 0xb87b56 : 0xd9a458;
    const w = isTruck ? 18 : 12;
    const h = isTruck ? 10 : 8;
    graphics.lineStyle(1, 0x724f37, 1);
    graphics.beginFill(bodyColor, 1);
    graphics.drawRoundedRect(-w / 2, -h / 2, w, h, 2);
    graphics.endFill();
    graphics.beginFill(0xe8d0b1, 0.55);
    graphics.drawRoundedRect(-w / 2 + 2, -h / 2 + 2, w - 4, h - 4, 2);
    graphics.endFill();
    const texture = renderer.app.renderer.generateTexture(graphics);
    const sprite = new PIXI.Sprite(texture);
    sprite.anchor.set(0.5);
    sprite.targetX = 0;
    sprite.targetY = 0;
    return sprite;
  }

  function clearVehicleSprites() {
    if (!renderer.vehicleLayer) return;
    for (const sprite of state.vehicleSprites.values()) {
      renderer.vehicleLayer.removeChild(sprite);
    }
    state.vehicleSprites.clear();
  }

  function resetRuntimeStats() {
    ui.clock.textContent = "0.0 s";
    ui.flow.textContent = "0 veh/h";
    ui.speed.textContent = "0 km/h";
    ui.density.textContent = "0 veh/km";
    ui.collision.textContent = "0";
    ui.nearMiss.textContent = "0";
    ui.throughput.textContent = "0";
    ui.reward.textContent = "0.00";
  }

  function setLabels() {
    ui.labelInflow.textContent = `${ui.inflow.value} veh/h`;
    ui.labelOnramp.textContent = `${ui.onramp.value} veh/h`;
    ui.labelTruck.textContent = `${ui.truck.value}%`;
    ui.labelTimewarp.textContent = `${Number(ui.timewarp.value).toFixed(1)}x`;
    ui.labelVmax.textContent = `${ui.vmax.value} km/h`;
    ui.labelAccel.textContent = `${ui.accel.value} m/s^2`;
    ui.labelBrake.textContent = `${ui.brake.value} m/s^2`;
    ui.labelPoliteness.textContent = Number(ui.politeness.value).toFixed(2);
    ui.labelLcThreshold.textContent = Number(ui.lcThreshold.value).toFixed(2);
  }

  function getVehicleProfilePayload() {
    return {
      inflow_vph: Number(ui.inflow.value),
      onramp_vph: Number(ui.onramp.value),
      truck_percent: Number(ui.truck.value),
      max_speed_kmh: Number(ui.vmax.value),
      max_accel_mps2: Number(ui.accel.value),
      max_brake_mps2: Number(ui.brake.value),
    };
  }

  function debounce(fn, waitMs) {
    let timeout = null;
    return (...args) => {
      if (timeout) clearTimeout(timeout);
      timeout = setTimeout(() => fn(...args), waitMs);
    };
  }

  function layoutBase() {
    const width = renderer.app.screen.width;
    const height = renderer.app.screen.height;
    const margin = 42;
    const lanePx = 22;
    const lanes = state.laneCount;
    const roadWidth = lanePx * lanes + 14;
    return { width, height, margin, lanePx, lanes, roadWidth };
  }

  function laneOffset(laneIndex, laneCount, lanePx) {
    return (laneIndex - (laneCount - 1) / 2) * lanePx;
  }

  function updateViewWindow(vehicles) {
    if (!vehicles.length) {
      state.viewWindowStart = 0;
      state.viewWindowSpan = Math.max(700, Math.min(1400, state.routeLengthM * 0.45));
      return;
    }
    const xs = vehicles.map((v) => v.x);
    const maxX = Math.max(...xs);
    const minX = Math.min(...xs);
    const span = Math.max(700, Math.min(state.routeLengthM, maxX - minX + 280));
    state.viewWindowSpan = span;
    state.viewWindowStart = Math.max(0, Math.min(state.routeLengthM - span, maxX - span * 0.62));
  }

  function drawRoadRibbon(points, roadWidth, laneCount, lanePx) {
    if (!points.length) return;

    const road = new PIXI.Graphics();
    road.lineStyle(roadWidth, 0x7f878f, 1);
    road.moveTo(points[0].x, points[0].y);
    for (let i = 1; i < points.length; i += 1) {
      road.lineTo(points[i].x, points[i].y);
    }
    renderer.roadLayer.addChild(road);

    const borderUp = new PIXI.Graphics();
    borderUp.lineStyle(2.5, 0x555b62, 1);
    borderUp.moveTo(points[0].x, points[0].y - roadWidth / 2);
    for (let i = 1; i < points.length; i += 1) {
      borderUp.lineTo(points[i].x, points[i].y - roadWidth / 2);
    }
    renderer.roadLayer.addChild(borderUp);

    const borderDown = new PIXI.Graphics();
    borderDown.lineStyle(2.5, 0x555b62, 1);
    borderDown.moveTo(points[0].x, points[0].y + roadWidth / 2);
    for (let i = 1; i < points.length; i += 1) {
      borderDown.lineTo(points[i].x, points[i].y + roadWidth / 2);
    }
    renderer.roadLayer.addChild(borderDown);

    for (let i = 1; i < laneCount; i += 1) {
      const offset = laneOffset(i - 0.5, laneCount, lanePx);
      const lane = new PIXI.Graphics();
      lane.lineStyle(2, 0xe9ecef, 0.9);
      lane.moveTo(points[0].x, points[0].y + offset);
      for (let j = 1; j < points.length; j += 1) {
        lane.lineTo(points[j].x, points[j].y + offset);
      }
      renderer.roadLayer.addChild(lane);
    }
  }

  function samplePoints(fn, count = 72) {
    const points = [];
    for (let i = 0; i <= count; i += 1) {
      points.push(fn(i / count));
    }
    return points;
  }

  function drawCorridorLayout() {
    const ctx = layoutBase();
    const points = samplePoints((t) => ({
      x: ctx.margin + (ctx.width - 2 * ctx.margin) * t,
      y: ctx.height * 0.56,
    }));
    drawRoadRibbon(points, ctx.roadWidth, ctx.lanes, ctx.lanePx);
  }

  function drawWeavingLayout() {
    const ctx = layoutBase();
    const points = samplePoints((t) => ({
      x: ctx.margin + (ctx.width - 2 * ctx.margin) * t,
      y: ctx.height * 0.56 + Math.sin(t * Math.PI * 2.0) * 56 + Math.sin(t * Math.PI * 4.0) * 10,
    }));
    drawRoadRibbon(points, ctx.roadWidth, ctx.lanes, ctx.lanePx);
  }

  function drawOnRampLayout() {
    const ctx = layoutBase();
    const centerY = (t) => ctx.height * 0.56 + Math.sin((t - 0.2) * Math.PI) * 24;
    const points = samplePoints((t) => ({
      x: ctx.margin + (ctx.width - 2 * ctx.margin) * t,
      y: centerY(t),
    }));
    drawRoadRibbon(points, ctx.roadWidth, ctx.lanes, ctx.lanePx);

    const start = { x: ctx.margin * 0.68, y: ctx.height * 0.86 };
    const control = { x: ctx.width * 0.22, y: ctx.height * 0.91 };
    const merge = {
      x: ctx.margin + (ctx.width - 2 * ctx.margin) * 0.42,
      y: centerY(0.42) + laneOffset(ctx.lanes - 1, ctx.lanes, ctx.lanePx),
    };

    const ramp = new PIXI.Graphics();
    ramp.lineStyle(ctx.lanePx * 1.35, 0x7f878f, 1);
    ramp.moveTo(start.x, start.y);
    ramp.quadraticCurveTo(control.x, control.y, merge.x, merge.y);
    renderer.roadLayer.addChild(ramp);

    const rampBorder = new PIXI.Graphics();
    rampBorder.lineStyle(2, 0x555b62, 1);
    rampBorder.moveTo(start.x, start.y);
    rampBorder.quadraticCurveTo(control.x, control.y, merge.x, merge.y);
    renderer.roadLayer.addChild(rampBorder);
  }

  function drawIntersectionLayout() {
    const ctx = layoutBase();
    const cx = ctx.width * 0.5;
    const cy = ctx.height * 0.55;

    const horizontal = new PIXI.Graphics();
    horizontal.beginFill(0x7f878f, 1);
    horizontal.drawRoundedRect(ctx.margin, cy - ctx.roadWidth / 2, ctx.width - 2 * ctx.margin, ctx.roadWidth, 14);
    horizontal.endFill();
    horizontal.lineStyle(3, 0x555b62, 1);
    horizontal.drawRoundedRect(ctx.margin, cy - ctx.roadWidth / 2, ctx.width - 2 * ctx.margin, ctx.roadWidth, 14);
    renderer.roadLayer.addChild(horizontal);

    const vertical = new PIXI.Graphics();
    vertical.beginFill(0x7f878f, 1);
    vertical.drawRoundedRect(cx - ctx.roadWidth / 2, ctx.margin * 0.8, ctx.roadWidth, ctx.height - ctx.margin * 1.2, 14);
    vertical.endFill();
    vertical.lineStyle(3, 0x555b62, 1);
    vertical.drawRoundedRect(cx - ctx.roadWidth / 2, ctx.margin * 0.8, ctx.roadWidth, ctx.height - ctx.margin * 1.2, 14);
    renderer.roadLayer.addChild(vertical);

    for (let i = 1; i < ctx.lanes; i += 1) {
      const offset = laneOffset(i - 0.5, ctx.lanes, ctx.lanePx);

      const laneH = new PIXI.Graphics();
      laneH.lineStyle(2, 0xe9ecef, 0.88);
      laneH.moveTo(ctx.margin + 8, cy + offset);
      laneH.lineTo(ctx.width - ctx.margin - 8, cy + offset);
      renderer.roadLayer.addChild(laneH);

      const laneV = new PIXI.Graphics();
      laneV.lineStyle(2, 0xe9ecef, 0.88);
      laneV.moveTo(cx + offset, ctx.margin + 8);
      laneV.lineTo(cx + offset, ctx.height - ctx.margin + 8);
      renderer.roadLayer.addChild(laneV);
    }
  }

  function drawRoundaboutLayout() {
    const ctx = layoutBase();
    const cx = ctx.width * 0.5;
    const cy = ctx.height * 0.54;
    const r = Math.min(ctx.width, ctx.height) * 0.235;

    const ring = new PIXI.Graphics();
    ring.lineStyle(ctx.roadWidth, 0x7f878f, 1);
    ring.drawCircle(cx, cy, r);
    renderer.roadLayer.addChild(ring);

    const ringBorder = new PIXI.Graphics();
    ringBorder.lineStyle(3, 0x555b62, 1);
    ringBorder.drawCircle(cx, cy, r + ctx.roadWidth / 2);
    ringBorder.drawCircle(cx, cy, r - ctx.roadWidth / 2);
    renderer.roadLayer.addChild(ringBorder);

    for (let i = 1; i < ctx.lanes; i += 1) {
      const laneCircle = new PIXI.Graphics();
      laneCircle.lineStyle(2, 0xe9ecef, 0.85);
      laneCircle.drawCircle(cx, cy, r - ctx.roadWidth / 2 + ctx.lanePx * i);
      renderer.roadLayer.addChild(laneCircle);
    }

    const arms = [
      [ctx.margin, cy, cx - r - ctx.roadWidth * 0.4, cy],
      [cx + r + ctx.roadWidth * 0.4, cy, ctx.width - ctx.margin, cy],
      [cx, ctx.margin * 0.8, cx, cy - r - ctx.roadWidth * 0.4],
      [cx, cy + r + ctx.roadWidth * 0.4, cx, ctx.height - ctx.margin * 0.4],
    ];
    for (const [x1, y1, x2, y2] of arms) {
      const arm = new PIXI.Graphics();
      arm.lineStyle(ctx.roadWidth * 0.75, 0x7f878f, 1);
      arm.moveTo(x1, y1);
      arm.lineTo(x2, y2);
      renderer.roadLayer.addChild(arm);
    }
  }

  function projectCorridorVehicle(vehicle) {
    const ctx = layoutBase();
    const t = clamp((vehicle.x - state.viewWindowStart) / Math.max(state.viewWindowSpan, 1), 0, 1);
    const x = ctx.margin + (ctx.width - 2 * ctx.margin) * t;
    const y = ctx.height * 0.56 + laneOffset(vehicle.lane_index, ctx.lanes, ctx.lanePx);
    return { x, y, heading: 0 };
  }

  function projectWeavingVehicle(vehicle) {
    const ctx = layoutBase();
    const t = clamp((vehicle.x - state.viewWindowStart) / Math.max(state.viewWindowSpan, 1), 0, 1);
    const x = ctx.margin + (ctx.width - 2 * ctx.margin) * t;
    const yBase = ctx.height * 0.56 + Math.sin(t * Math.PI * 2.0) * 56 + Math.sin(t * Math.PI * 4.0) * 10;
    const y = yBase + laneOffset(vehicle.lane_index, ctx.lanes, ctx.lanePx);
    const dy = Math.PI * 2.0 * 56 * Math.cos(t * Math.PI * 2.0) + Math.PI * 4.0 * 10 * Math.cos(t * Math.PI * 4.0);
    const heading = Math.atan2(dy, ctx.width - 2 * ctx.margin);
    return { x, y, heading };
  }

  function projectOnRampVehicle(vehicle) {
    const ctx = layoutBase();
    const t = clamp((vehicle.x - state.viewWindowStart) / Math.max(state.viewWindowSpan, 1), 0, 1);
    const centerY = (u) => ctx.height * 0.56 + Math.sin((u - 0.2) * Math.PI) * 24;
    const rampLane = ctx.lanes - 1;

    if (vehicle.lane_index === rampLane && t < 0.42) {
      const u = t / 0.42;
      const start = { x: ctx.margin * 0.68, y: ctx.height * 0.86 };
      const control = { x: ctx.width * 0.22, y: ctx.height * 0.91 };
      const end = {
        x: ctx.margin + (ctx.width - 2 * ctx.margin) * 0.42,
        y: centerY(0.42) + laneOffset(rampLane, ctx.lanes, ctx.lanePx),
      };
      const x = (1 - u) * (1 - u) * start.x + 2 * (1 - u) * u * control.x + u * u * end.x;
      const y = (1 - u) * (1 - u) * start.y + 2 * (1 - u) * u * control.y + u * u * end.y;
      const dx = 2 * (1 - u) * (control.x - start.x) + 2 * u * (end.x - control.x);
      const dy = 2 * (1 - u) * (control.y - start.y) + 2 * u * (end.y - control.y);
      return { x, y, heading: Math.atan2(dy, dx) };
    }

    const x = ctx.margin + (ctx.width - 2 * ctx.margin) * t;
    const y = centerY(t) + laneOffset(vehicle.lane_index, ctx.lanes, ctx.lanePx);
    const dy = Math.PI * 24 * Math.cos((t - 0.2) * Math.PI);
    return { x, y, heading: Math.atan2(dy, ctx.width - 2 * ctx.margin) };
  }

  function projectIntersectionVehicle(vehicle) {
    const ctx = layoutBase();
    const t = clamp(vehicle.x / Math.max(state.routeLengthM, 1), 0, 1);
    const cx = ctx.width * 0.5;
    const cy = ctx.height * 0.55;
    const split = Math.max(1, Math.ceil(ctx.lanes / 2));

    if (vehicle.lane_index < split) {
      const x = ctx.margin + (ctx.width - 2 * ctx.margin) * t;
      const y = cy + laneOffset(vehicle.lane_index, split, ctx.lanePx);
      return { x, y, heading: 0 };
    }

    const verticalLaneIndex = vehicle.lane_index - split;
    const verticalLanes = Math.max(1, ctx.lanes - split);
    const x = cx + laneOffset(verticalLaneIndex, verticalLanes, ctx.lanePx);
    const y = ctx.margin * 0.9 + (ctx.height - ctx.margin * 1.3) * t;
    return { x, y, heading: Math.PI / 2 };
  }

  function projectRoundaboutVehicle(vehicle) {
    const ctx = layoutBase();
    const cx = ctx.width * 0.5;
    const cy = ctx.height * 0.54;
    const t = clamp(vehicle.x / Math.max(state.routeLengthM, 1), 0, 1);
    const angle = -Math.PI * 0.35 + t * Math.PI * 1.9;
    const baseR = Math.min(ctx.width, ctx.height) * 0.235;
    const laneR = baseR + laneOffset(vehicle.lane_index, ctx.lanes, ctx.lanePx * 0.78);
    return {
      x: cx + laneR * Math.cos(angle),
      y: cy + laneR * Math.sin(angle),
      heading: angle + Math.PI / 2,
    };
  }

  function clamp(value, min, max) {
    return Math.min(max, Math.max(min, value));
  }
})();
