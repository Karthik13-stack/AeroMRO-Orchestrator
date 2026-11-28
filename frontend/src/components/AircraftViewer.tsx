/** Interactive sensor map: a simple airliner that can be dragged to rotate, with one selectable marker per channel.
 * Renders only when something changes (frameloop "demand"); no idle animation on the console. */
import { Canvas, useThree, type ThreeEvent } from "@react-three/fiber";
import { useEffect, useMemo, useRef, useState } from "react";
import * as THREE from "three";
import { CHANNELS, type ChannelId } from "../lib/fleet";
import type { Severity } from "../lib/types";

export interface AircraftViewerProps {
  aircraftId: string;
  severity: Record<ChannelId, Severity | null>;
  selected: ChannelId;
  onSelect: (c: ChannelId) => void;
}

// nose points to +x, so the aircraft's LEFT side is -z
const MARKERS: Record<ChannelId, [number, number, number]> = {
  strain_amp: [0.35, 0.08, -1.15],
  hyd_press: [-0.2, -0.38, 0.05],
  gbox_vib: [1.25, -0.32, -1.0],
};
const COLOURS: Record<Severity | "OK", string> = { OK: "#d4d4d8", ADVISORY: "#7fb0d6", CAUTION: "#f2a93b", WARNING: "#ef6a6e" };

function wingShape(tip = 2.9): THREE.ExtrudeGeometry {
  const s = new THREE.Shape();
  s.moveTo(0, 0); s.lineTo(1.5, 0); s.lineTo(tip * 0.55 + 0.6, tip); s.lineTo(tip * 0.55 + 0.1, tip); s.lineTo(0.1, 0.55); s.closePath();
  const g = new THREE.ExtrudeGeometry(s, { depth: 0.05, bevelEnabled: false });
  g.rotateX(-Math.PI / 2);
  g.translate(-0.4, 0, 0);
  return g;
}

function Part({ geometry, ...props }: { geometry: THREE.BufferGeometry; position?: [number, number, number]; scale?: [number, number, number] }) {
  const edges = useMemo(() => new THREE.EdgesGeometry(geometry, 25), [geometry]);
  return (
    <group {...props}>
      <mesh geometry={geometry}><meshStandardMaterial color="#a4a6ad" metalness={0.15} roughness={0.6} transparent opacity={0.9} side={THREE.DoubleSide} /></mesh>
      <lineSegments geometry={edges}><lineBasicMaterial color="#b9b9bf" transparent opacity={0.35} /></lineSegments>
    </group>
  );
}

function Airliner() {
  const g = useMemo(() => {
    const cyl = (r1: number, r2: number, h: number) => new THREE.CylinderGeometry(r1, r2, h, 20, 1).rotateZ(Math.PI / 2);
    const fin = new THREE.Shape();
    fin.moveTo(0, 0); fin.lineTo(0.9, 0); fin.lineTo(0.35, 1.0); fin.lineTo(0.05, 1.0); fin.closePath();
    return {
      fus: cyl(0.34, 0.34, 4.4),
      nose: new THREE.ConeGeometry(0.34, 1.0, 20).rotateZ(-Math.PI / 2),
      tail: new THREE.ConeGeometry(0.34, 1.5, 20).rotateZ(Math.PI / 2),
      wing: wingShape(), hstab: wingShape(1.1),
      fin: new THREE.ExtrudeGeometry(fin, { depth: 0.05, bevelEnabled: false }),
      engine: cyl(0.2, 0.17, 0.9),
    };
  }, []);
  return (
    <group>
      <Part geometry={g.fus} />
      <Part geometry={g.nose} position={[2.7, 0, 0]} />
      <Part geometry={g.tail} position={[-2.95, 0, 0]} />
      <Part geometry={g.wing} position={[0.2, -0.05, -0.3]} />
      <Part geometry={g.wing} position={[0.2, -0.05, 0.3]} scale={[1, 1, -1]} />
      <Part geometry={g.hstab} position={[-2.4, 0.05, -0.2]} />
      <Part geometry={g.hstab} position={[-2.4, 0.05, 0.2]} scale={[1, 1, -1]} />
      <Part geometry={g.fin} position={[-2.6, 0.3, -0.025]} />
      <Part geometry={g.engine} position={[0.9, -0.32, -1.0]} />
      <Part geometry={g.engine} position={[0.9, -0.32, 1.0]} />
    </group>
  );
}

function Marker({ id, severity, selected, onSelect }: { id: ChannelId; severity: Severity | null; selected: boolean; onSelect: (c: ChannelId) => void }) {
  const colour = COLOURS[severity ?? "OK"];
  const click = (e: ThreeEvent<MouseEvent>) => { e.stopPropagation(); onSelect(id); };
  return (
    <group position={MARKERS[id]}>
      <mesh onClick={click} renderOrder={2}>
        <sphereGeometry args={[severity ? 0.15 : 0.1, 20, 20]} />
        <meshBasicMaterial color={colour} depthTest={false} transparent />
      </mesh>
      {(selected || severity) && (
        <mesh onClick={click} renderOrder={1}>
          <sphereGeometry args={[selected ? 0.32 : 0.24, 20, 20]} />
          <meshBasicMaterial color={colour} depthTest={false} transparent opacity={selected ? 0.35 : 0.2} />
        </mesh>
      )}
    </group>
  );
}

function Rig({ yaw, pitch }: { yaw: number; pitch: number }) {
  const { camera, invalidate, size } = useThree();
  useEffect(() => {
    const r = size.width < 520 ? 14 : 9.2;
    camera.position.set(r * Math.cos(pitch) * Math.cos(yaw), r * Math.sin(pitch), r * Math.cos(pitch) * Math.sin(yaw));
    camera.lookAt(0, 0, 0);
    invalidate();
  }, [camera, invalidate, size.width, yaw, pitch]);
  return null;
}

export default function AircraftViewer({ aircraftId, severity, selected, onSelect }: AircraftViewerProps) {
  const [view, setView] = useState({ yaw: -0.95, pitch: 0.55 });
  const drag = useRef<{ x: number; y: number } | null>(null);
  const turn = (dx: number, dy: number) => setView((v) => ({ yaw: v.yaw + dx, pitch: Math.min(1.45, Math.max(-0.3, v.pitch + dy)) }));
  const label = CHANNELS.map((c) => `${c.short} ${severity[c.id] ?? "nominal"}`).join(", ");
  return (
    <div className="viewer" tabIndex={0} role="group" aria-label={`3D sensor map of ${aircraftId}: ${label}. Arrow keys rotate.`}
      onPointerDown={(e) => { drag.current = { x: e.clientX, y: e.clientY }; }}
      onPointerMove={(e) => {
        if (!drag.current || !(e.buttons & 1)) return;
        turn((e.clientX - drag.current.x) * 0.008, (e.clientY - drag.current.y) * 0.006);
        drag.current = { x: e.clientX, y: e.clientY };
      }}
      onPointerUp={() => { drag.current = null; }}
      onKeyDown={(e) => {
        const step: Record<string, [number, number]> = { ArrowLeft: [-0.15, 0], ArrowRight: [0.15, 0], ArrowUp: [0, 0.1], ArrowDown: [0, -0.1] };
        const s = step[e.key];
        if (s) { e.preventDefault(); turn(...s); }
      }}>
      <Canvas frameloop="demand" dpr={[1, 1.75]} camera={{ fov: 38, position: [5, 4.5, -7] }} gl={{ antialias: true, alpha: true }}>
        <ambientLight intensity={1.1} />
        <directionalLight position={[5, 10, 7]} intensity={1.6} />
        <Rig yaw={view.yaw} pitch={view.pitch} />
        <Airliner />
        {CHANNELS.map((c) => <Marker key={c.id} id={c.id} severity={severity[c.id]} selected={selected === c.id} onSelect={onSelect} />)}
      </Canvas>
      <span className="chip viewer-id">{aircraftId}</span>
    </div>
  );
}
