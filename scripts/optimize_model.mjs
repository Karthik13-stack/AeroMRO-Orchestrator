// Prepare the story-page airliner from the downloaded source model (dev-time only; the output is committed).
//   Source: "Airbus A320" by Blender Studio, CC BY 4.0, https://sketchfab.com/3d-models/airbus-a320-d3b0dc06ae174031b87403144b15de61
//   Changes: removed the airline name and logos (plain white body, slate fin), made glazing opaque,
//   simplified the mesh, compressed it with meshopt.
// Run from a scratch folder that has @gltf-transform/core, /functions, /extensions (v4) and meshoptimizer installed:
//   node optimize_model.mjs <source.glb> <output-dir>
import { NodeIO } from "@gltf-transform/core";
import { ALL_EXTENSIONS, EXTMeshoptCompression } from "@gltf-transform/extensions";
import { dedup, flatten, join, prune, quantize, reorder, simplify, weld } from "@gltf-transform/functions";
import { MeshoptDecoder, MeshoptEncoder, MeshoptSimplifier } from "meshoptimizer";
import fs from "node:fs";
import path from "node:path";

const [source, outDir] = process.argv.slice(2);
await Promise.all([MeshoptDecoder.ready, MeshoptEncoder.ready, MeshoptSimplifier.ready]);
const io = new NodeIO().registerExtensions(ALL_EXTENSIONS)
  .registerDependencies({ "meshopt.decoder": MeshoptDecoder, "meshopt.encoder": MeshoptEncoder });

const triangles = (doc) => doc.getRoot().listMeshes().flatMap((m) => m.listPrimitives())
  .reduce((n, p) => n + (p.getIndices() ?? p.getAttribute("POSITION")).getCount() / 3, 0);

for (const [name, target, error] of [["airliner-high.glb", 140000, 0.001], ["airliner-low.glb", 45000, 0.006]]) {
  const doc = await io.read(source);
  for (const m of doc.getRoot().listMaterials()) {
    const id = m.getName();
    if (id === "logo") m.setBaseColorTexture(null).setBaseColorFactor([0.9, 0.9, 0.9, 1]).setRoughnessFactor(0.25);
    if (id === "plane_body.001") m.setBaseColorTexture(null).setBaseColorFactor([0.018, 0.03, 0.05, 1]).setRoughnessFactor(0.35);
    if (id === "windows_side") m.setAlphaMode("OPAQUE");
    if (id === "cockpit_glass") m.setAlphaMode("OPAQUE").setBaseColorFactor([0.015, 0.022, 0.03, 1]).setMetallicFactor(0.4).setRoughnessFactor(0.08);
    if (id === "plane_body" || id === "door") m.setRoughnessFactor(0.28);
  }
  // clear coat and transmission cost a second render pass and add little at this size
  for (const ext of doc.getRoot().listExtensionsUsed()) ext.dispose();
  for (const t of doc.getRoot().listTextures()) if (!t.listParents().some((p) => p.propertyType === "Material")) t.dispose();

  await doc.transform(dedup(), flatten(), join(), weld());
  const before = triangles(doc);
  await doc.transform(simplify({ simplifier: MeshoptSimplifier, ratio: target / before, error }), prune(),
    reorder({ encoder: MeshoptEncoder }), quantize({ quantizePosition: 16, quantizeNormal: 10 }));
  doc.createExtension(EXTMeshoptCompression).setRequired(true)
    .setEncoderOptions({ method: EXTMeshoptCompression.EncoderMethod.QUANTIZE });
  const asset = doc.getRoot().getAsset();
  asset.copyright = "Airbus A320 by Blender Studio (https://sketchfab.com/Blend_GUY), CC BY 4.0, modified: livery removed, simplified, compressed";
  const out = path.join(outDir, name);
  await io.write(out, doc);
  console.log(`${name}: ${before} -> ${triangles(doc)} triangles, ${(fs.statSync(out).size / 1048576).toFixed(2)} MB`);
}
