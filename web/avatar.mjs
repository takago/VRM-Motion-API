// Original rigid VRM 1.0 preview robot. All lengths are in meters.
import * as T from "three";
import { GLTFExporter } from "three/addons/exporters/GLTFExporter.js";
import { RoundedBoxGeometry } from "three/addons/geometries/RoundedBoxGeometry.js";
import { writeFileSync } from "node:fs";

globalThis.FileReader = class {
  async readAsArrayBuffer(blob) {
    this.result = await blob.arrayBuffer();
    this.onloadend();
  }
};
const scene = new T.Scene(),
  bones = {};
function bone(name, parent, x, y, z = 0) {
  const b = new T.Group();
  b.name = name;
  b.position.set(x, y, z);
  parent.add(b);
  bones[name] = b;
  return b;
}
const paint = (color, roughness = 0.45, metalness = 0.06) =>
  new T.MeshStandardMaterial({ color, roughness, metalness });
const white = paint(0xf6f9f8),
  ink = paint(0x203449),
  aqua = paint(0x00afa1),
  glass = paint(0x112436, 0.26, 0.18),
  amber = paint(0xff8134),
  light = paint(0x61ffea);
light.emissive.setHex(0x38fce3);
const sphere = new T.SphereGeometry(1, 32, 20);
function piece(parent, geometry, material, x, y, z, sx = 1, sy = 1, sz = 1) {
  const m = new T.Mesh(geometry, material);
  m.position.set(x, y, z);
  m.scale.set(sx, sy, sz);
  parent.add(m);
  return m;
}
function ball(p, m, x, y, z, a, b = a, c = a) {
  return piece(p, sphere, m, x, y, z, a, b, c);
}
function box(p, m, x, y, z, w, h, d, r) {
  return piece(p, new RoundedBoxGeometry(w, h, d, 3, r), m, x, y, z);
}
function rod(p, m, x, y, z, r, length, horizontal = false) {
  const mesh = piece(p, new T.CapsuleGeometry(r, length, 8, 24), m, x, y, z);
  if (horizontal) mesh.rotation.z = Math.PI / 2;
}
const hips = bone("hips", scene, 0, 0.88);
box(hips, ink, 0, 0.012, 0, 0.36, 0.185, 0.244, 0.081);
box(hips, white, 0, -0.026, 0.012, 0.334, 0.148, 0.247, 0.072);
const spine = bone("spine", hips, 0, 0.095);
ball(spine, ink, 0, 0.04, 0, 0.149, 0.154, 0.119);
ball(spine, aqua, 0, 0.055, 0, 0.156, 0.081, 0.125);
const chest = bone("chest", spine, 0, 0.125);
box(chest, white, 0, 0.083, 0, 0.394, 0.325, 0.286, 0.129);
box(chest, ink, 0, 0.09, 0.139, 0.139, 0.066, 0.022, 0.011);
for (let i = -1; i <= 1; i++)
  ball(chest, i === 1 ? amber : light, i * 0.034, 0.09, 0.153, 0.009);
const neck = bone("neck", chest, 0, 0.27);
rod(neck, ink, 0, 0, 0, 0.085, 0.082);
const head = bone("head", neck, 0, 0.07);
box(head, white, 0, 0.17, 0, 0.588, 0.448, 0.47, 0.193);
box(head, ink, 0, 0.165, 0.108, 0.539, 0.351, 0.308, 0.15);
box(head, glass, 0, 0.168, 0.134, 0.52, 0.331, 0.288, 0.14);
for (const side of ["left", "right"]) {
  const s = side === "left" ? 1 : -1;
  rod(head, light, 0.099 * s, 0.179, 0.278, 0.019, 0.057);
  ball(head, ink, s * 0.28, 0.153, 0.006, 0.067, 0.128, 0.123);
  ball(head, aqua, s * 0.302, 0.153, 0.006, 0.056, 0.109, 0.106);
  ball(head, white, s * 0.338, 0.153, 0.006, 0.028, 0.064, 0.063);
  const shoulder = bone(side + "Shoulder", chest, s * 0.132, 0.135);
  const arm = bone(side + "UpperArm", shoulder, s * 0.106, 0);
  ball(arm, ink, 0, 0, 0, 0.089);
  rod(arm, white, s * 0.132, 0, 0, 0.074, 0.138, true);
  ball(arm, aqua, s * 0.076, 0, 0, 0.035, 0.078, 0.078);
  const fore = bone(side + "LowerArm", arm, s * 0.277, 0);
  ball(fore, ink, 0, 0, 0, 0.067);
  rod(fore, white, s * 0.124, 0, 0, 0.08, 0.112, true);
  ball(fore, aqua, s * 0.194, 0, 0, 0.036, 0.074, 0.074);
  const hand = bone(side + "Hand", fore, s * 0.243, 0);
  ball(hand, ink, s * 0.048, 0, 0, 0.096, 0.069, 0.076);
  ball(hand, ink, s * 0.033, -0.014, 0.066, 0.048);
  const leg = bone(side + "UpperLeg", hips, s * 0.108, -0.051);
  ball(leg, ink, 0, 0, 0, 0.086);
  rod(leg, white, 0, -0.18, 0, 0.089, 0.173);
  const shin = bone(side + "LowerLeg", leg, 0, -0.348);
  ball(shin, ink, 0, 0, 0, 0.081);
  rod(shin, white, 0, -0.193, 0, 0.092, 0.181);
  ball(shin, aqua, 0, -0.249, 0, 0.094, 0.043, 0.094);
  const foot = bone(side + "Foot", shin, 0, -0.36);
  box(foot, ink, 0, -0.079, 0.049, 0.199, 0.081, 0.327, 0.04);
  box(foot, white, 0, -0.014, 0.046, 0.2, 0.139, 0.327, 0.066);
  bone(side + "Toes", foot, 0, -0.061, 0.148);
}
rod(head, ink, 0, 0.43, 0, 0.014, 0.102);
ball(head, amber, 0, 0.5, 0, 0.044);
const glb = Buffer.from(
  await new GLTFExporter().parseAsync(scene, { binary: true, trs: true }),
);
const size = glb.readUInt32LE(12);
const doc = JSON.parse(glb.subarray(20, 20 + size));
const humanBones = Object.fromEntries(
  Object.keys(bones).map((name) => [
    name,
    { node: doc.nodes.findIndex((n) => n.name === name) },
  ]),
);
doc.extensionsUsed = [...(doc.extensionsUsed || []), "VRMC_vrm"];
doc.extensions = {
  ...doc.extensions,
  VRMC_vrm: {
    specVersion: "1.0",
    meta: {
      name: "Milo",
      version: "1.0",
      authors: ["VRM-Motion-API"],
      licenseUrl: "https://vrm.dev/licenses/1.0/",
    },
    humanoid: { humanBones },
  },
};
const json = Buffer.from(JSON.stringify(doc));
const pad = Buffer.alloc((4 - (json.length % 4)) % 4, 32);
const out = Buffer.concat([
  glb.subarray(0, 20),
  json,
  pad,
  glb.subarray(20 + size),
]);
out.writeUInt32LE(out.length, 8);
out.writeUInt32LE(json.length + pad.length, 12);
writeFileSync("../motion_api/ui/milo.vrm", out);
