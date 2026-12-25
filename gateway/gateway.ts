import { readFileSync } from "node:fs";
import coap from "coap";
import mqtt from "mqtt";

interface Probe {
  id: string;
  zone: string;
  url: string;
}

interface Reading {
  vwc?: number;
  battery?: number;
  seq?: number;
}

const SLOW_S = 5;
const FAST_S = 1;
const SILENCE_LIMIT_S = 3 * SLOW_S;

const configPath = process.env.CONFIG_PATH ?? "/config/greenhouse.json";
const probes: Probe[] = JSON.parse(readFileSync(configPath, "utf8")).probes;

const STATUS = "greenhouse/status/gateway";
const mqttClient = mqtt.connect(
  process.env.MQTT_URL ?? "mqtt://mosquitto:1883",
  {
    clientId: "gateway",
    username: "gateway",
    password: process.env.MQTT_GATEWAY_PASSWORD,
    keepalive: 15,
    will: {
      topic: STATUS,
      payload: Buffer.from("offline"),
      qos: 1,
      retain: true,
    },
  },
);

function parse(payload: Buffer): Record<string, unknown> | null {
  try {
    const body: unknown = JSON.parse(payload.toString());
    return typeof body === "object" ? (body as Record<string, unknown>) : null;
  } catch {
    return null;
  }
}

class ProbeLink {
  private lastSeen = 0;
  private online: boolean | null = null;
  private stream: coap.ObserveReadStream | null = null;
  private readonly probe: Probe;

  constructor(probe: Probe) {
    this.probe = probe;
  }

  start() {
    this.connect();
    setInterval(() => this.checkSilence(), SLOW_S * 1000);
  }

  private connect() {
    const request = coap.request({
      ...this.target("soil"),
      method: "GET",
      observe: true,
    });
    request.on("response", (response) => {
      this.stream?.close();
      this.stream = response as coap.ObserveReadStream;
      this.stream.on("data", (chunk: Buffer) => this.receive(chunk));
      this.stream.on("error", () => {});
    });
    request.on("error", (error) => {
      console.log(`${this.probe.id}: ${error.message}`);
    });
    request.end();
  }

  private receive(payload: Buffer): void {
    const reading = parse(payload) as Reading | null;
    if (!reading)
      return console.log(`${this.probe.id}: ignored a malformed payload`);
    if (typeof reading.vwc !== "number") return;
    this.lastSeen = Date.now();
    this.setOnline(true);
    const body = {
      vwc: reading.vwc,
      battery: reading.battery,
      seq: reading.seq,
      probe: this.probe.id,
      ts: Date.now(),
    };
    mqttClient.publish(
      `greenhouse/${this.probe.zone}/soil`,
      JSON.stringify(body),
    );
  }

  private checkSilence(): void {
    if (Date.now() - this.lastSeen < SILENCE_LIMIT_S * 1000) return;
    this.setOnline(false);
    this.connect();
  }

  private setOnline(online: boolean): void {
    if (this.online === online) return;
    this.online = online;
    console.log(`${this.probe.id}: ${online ? "online" : "offline"}`);
    mqttClient.publish(
      `greenhouse/status/${this.probe.id}`,
      online ? "online" : "offline",
      {
        qos: 1,
        retain: true,
      },
    );
  }

  setSampling(seconds: number): void {
    const request = coap.request({
      ...this.target("config"),
      method: "PUT",
      confirmable: true,
    });
    request.setOption("Content-Format", "application/json");
    request.on("response", (response) => {
      console.log(`${this.probe.id}: interval ${seconds}s -> ${response.code}`);
    });
    request.on("error", (error) =>
      console.log(`${this.probe.id}: ${error.message}`),
    );
    request.end(JSON.stringify({ interval_s: seconds }));
  }

  private target(resource: string) {
    const { hostname, port, pathname } = new URL(this.probe.url);
    return {
      hostname,
      port: Number(port || 5683),
      pathname: `${pathname}/${resource}`,
      agent: new coap.Agent({ type: "udp4" }),
    };
  }
}

const links = new Map(
  probes.map((probe) => [probe.zone, new ProbeLink(probe)]),
);
for (const link of links.values()) {
  link.start();
}

mqttClient.on("connect", () => {
  console.log("MQTT: connected");
  mqttClient.publish(STATUS, "online", { qos: 1, retain: true });
  mqttClient.subscribe("greenhouse/+/actuator/valve/state", { qos: 1 });
});

mqttClient.on("error", (error) => console.log(`MQTT: ${error.message}`));

const valves = new Map<string, string>();

mqttClient.on("message", (topic, payload) => {
  const zone = topic.split("/")[1];
  const state = parse(payload)?.state;
  if (typeof state !== "string") return;
  if (valves.get(zone) === state) return;
  valves.set(zone, state);
  links.get(zone)?.setSampling(state === "on" ? FAST_S : SLOW_S);
});
