import {
  BufferAttribute, Color, DoubleSide, InstancedBufferAttribute, InstancedBufferGeometry, ShaderMaterial, Vector3, Vector4,
} from 'three'
import { BANDS } from '@/lib/levels'
import { MAX_SATELLITES } from './pose'

/** One iron filing: thin, six-pointed, sharp at both ends. */
export function needleGeometry(count: number): InstancedBufferGeometry {
  const geometry = new InstancedBufferGeometry()
  const middle = [[1, 0], [0, 1], [-1, 0], [0, -1]] as const
  const points: number[] = []
  middle.forEach(([x, z], index) => {
    const [nextX, nextZ] = middle[(index + 1) % 4] ?? middle[0]
    points.push(0, 1, 0, x, 0.42, z, nextX, 0.42, nextZ)
    points.push(0, 0, 0, nextX, 0.42, nextZ, x, 0.42, z)
  })
  geometry.setAttribute('position', new BufferAttribute(new Float32Array(points), 3))

  const place = new Float32Array(count * 3)
  const seed = new Float32Array(count)
  const golden = Math.PI * (3 - Math.sqrt(5))
  // A repeatable scatter: the same core on every start.
  const chance = (index: number, salt: number): number => Math.abs((Math.sin(index * 127.1 + salt * 311.7) * 43758.5453) % 1)
  const spacing = Math.sqrt((4 * Math.PI) / count)
  for (let index = 0; index < count; index += 1) {
    // Evenly spread, then nudged: filings fall next to each other, not on a grid.
    const y = Math.max(-1, Math.min(1, 1 - (2 * (index + 0.5)) / count + (chance(index, 1) - 0.5) * spacing * 0.8))
    const turn = index * golden + (chance(index, 2) - 0.5) * spacing
    const ring = Math.sqrt(1 - y * y)
    place.set([Math.cos(turn) * ring, y, Math.sin(turn) * ring], index * 3)
    seed[index] = chance(index, 3)
  }
  geometry.setAttribute('home', new InstancedBufferAttribute(place, 3))
  geometry.setAttribute('seed', new InstancedBufferAttribute(seed, 1))
  geometry.instanceCount = count
  return geometry
}

const vertexShader = /* glsl */ `
  uniform float uFlow, uTurn, uStand, uComb, uSize, uScan, uScanAt, uRipple, uSaid;
  uniform float uHeard[${BANDS}];
  uniform vec3 uPoles[${MAX_SATELLITES}];
  uniform vec4 uTints[${MAX_SATELLITES}];
  attribute vec3 home;
  attribute float seed;
  varying vec3 vAxis, vPoint, vTint;
  varying float vGlow, vAlong;

  vec3 drift(vec3 p, float t) {
    vec3 v = vec3(
      sin(p.y * 2.6 + t) + cos(p.z * 3.1 - t * 0.7),
      sin(p.z * 2.3 + t * 0.9) + cos(p.x * 2.9 + t * 0.6),
      sin(p.x * 3.0 - t * 0.8) + cos(p.y * 2.4 + t * 0.5));
    return normalize(v - dot(v, p) * p + 1e-4);
  }

  void main() {
    // The surface turns. What pulls at it stays where it is.
    vec3 place = vec3(home.x * cos(uTurn) + home.z * sin(uTurn), home.y, home.z * cos(uTurn) - home.x * sin(uTurn));
    float t = uFlow;

    // Loose drift, or lines combed around an axis that turns slowly, alternating like the lanes of a road.
    vec3 axis = normalize(vec3(sin(t * 0.21) * 0.5, 1.0, cos(t * 0.17) * 0.5));
    float height = dot(place, axis);
    float lane = sin(height * 15.0);
    vec3 around = normalize(cross(axis, place) + 1e-4) * (lane >= 0.0 ? 1.0 : -1.0);
    vec3 lying = normalize(mix(drift(place, t), around, uComb));

    // The microphone lifts one band of latitude for each band of pitch.
    float slot = clamp(abs(place.y) * ${BANDS}.0, 0.0, ${BANDS - 1}.0);
    float heard = mix(uHeard[int(slot)], uHeard[int(min(slot + 1.0, ${BANDS - 1}.0))], fract(slot));

    float stand = uStand + heard * 0.95 + seed * 0.08;
    float lift = heard * 0.2;
    vec3 pull = vec3(0.0);
    vec3 tint = vec3(0.0);
    float tinted = 0.0;
    for (int index = 0; index < ${MAX_SATELLITES}; index += 1) {
      float strength = uTints[index].w;
      if (strength < 0.01) continue;
      vec3 pole = uPoles[index];
      float near = pow(max(dot(place, normalize(pole)), 0.0), 7.0) * strength;
      pull += normalize(pole - place) * near;
      tint += uTints[index].rgb * near;
      tinted += near;
      stand += near * 0.85;
      lift += near * 0.1;
    }

    // The voice of NEXUS leaves the middle as rings, a finished plan as a single one from the top.
    float front = acos(clamp(place.z, -1.0, 1.0));
    float ring = sin(front * 9.0 - t * 3.2 - uSaid * 2.0) * uSaid * exp(-front * 0.8);
    lift += ring * 0.13;
    stand += max(ring, 0.0) * 0.8;
    float falling = 1.0 - smoothstep(0.0, 0.34, abs((1.0 - place.y) * 0.5 - uRipple * 1.3 + 0.15));
    falling *= step(0.001, uRipple) * (1.0 - uRipple);
    stand += falling * 0.8;

    vec3 up = normalize(mix(lying, normalize(place + pull * 1.4), clamp(stand, 0.0, 1.0)));
    vec3 side = normalize(cross(up, abs(up.y) < 0.95 ? vec3(0.0, 1.0, 0.0) : vec3(1.0, 0.0, 0.0)));
    vec3 deep = cross(side, up);

    float length_ = uSize * (4.4 + seed * 3.4 + clamp(stand, 0.0, 1.2) * 4.2);
    float width = uSize * (0.2 + seed * 0.08);
    vec3 point = place * (1.0 + lift) + side * position.x * width + up * (position.y - 0.4 * (1.0 - stand)) * length_ + deep * position.z * width;

    float pulse = uComb * smoothstep(0.72, 1.0, sin(atan(place.z, place.x) * 2.0 * sign(lane) + t * 2.6 + floor(height * 4.8) * 1.7));
    float scanning = uScan * (1.0 - smoothstep(0.0, 0.16, abs(place.y - uScanAt)));
    vGlow = heard * 0.9 + pulse * 0.7 + scanning * 1.2 + falling * 1.1 + max(ring, 0.0) * 1.5 + tinted * 0.75;
    vTint = tinted > 0.001 ? tint / tinted : vec3(0.0);
    vTint *= clamp(tinted * 1.6, 0.0, 1.0);
    vAlong = position.y;
    vAxis = normalize(mat3(modelMatrix) * up);
    vec4 world = modelMatrix * vec4(point, 1.0);
    vPoint = world.xyz;
    gl_Position = projectionMatrix * viewMatrix * world;
  }
`

const fragmentShader = /* glsl */ `
  uniform vec3 uCyan, uBlue, uKey, uFill;
  uniform float uEnergy;
  varying vec3 vAxis, vPoint, vTint;
  varying float vGlow, vAlong;

  // A needle has no front. Light slides along it, as it does along a hair or a brushed wire.
  float sheen(vec3 light, vec3 eye, float sharp) {
    vec3 between = normalize(light + eye);
    float along = dot(vAxis, between);
    return pow(sqrt(max(0.0, 1.0 - along * along)), sharp);
  }

  void main() {
    vec3 eye = normalize(cameraPosition - vPoint);
    vec3 around = normalize(vPoint);
    float facing = dot(around, eye);
    float day = max(0.0, dot(around, uKey));
    float key = sheen(uKey, eye, 90.0) * smoothstep(-0.25, 0.9, dot(around, uKey));
    float fill = sheen(uFill, eye, 26.0) * smoothstep(-0.1, 1.0, dot(around, uFill));
    float rim = pow(1.0 - abs(facing), 4.0);

    vec3 metal = vec3(0.016, 0.023, 0.028) + vec3(0.075, 0.105, 0.12) * day * day;
    vec3 lit = uCyan * key * 1.9 + uBlue * fill * 0.85 + mix(uBlue, uCyan, 0.5) * rim * 0.12;
    vec3 colour = metal + lit * uEnergy;
    vec3 own = mix(mix(uBlue, uCyan, clamp(vGlow, 0.0, 1.0)), vTint, clamp(length(vTint) * 1.2, 0.0, 1.0));
    colour += own * vGlow * (0.35 + 0.65 * smoothstep(0.0, 1.0, vAlong));
    colour *= smoothstep(-0.55, 0.35, facing) * 0.92 + 0.08;
    gl_FragColor = vec4(colour, 1.0);
    #include <colorspace_fragment>
  }
`

export function needleMaterial(): ShaderMaterial {
  return new ShaderMaterial({
    vertexShader,
    fragmentShader,
    side: DoubleSide,
    uniforms: {
      uFlow: { value: 0 },
      uTurn: { value: 0 },
      uStand: { value: 0.1 },
      uComb: { value: 0 },
      uEnergy: { value: 0 },
      uSize: { value: 0.03 },
      uScan: { value: 0 },
      uScanAt: { value: 0 },
      uRipple: { value: 0 },
      uSaid: { value: 0 },
      uHeard: { value: new Float32Array(BANDS) },
      uPoles: { value: Array.from({ length: MAX_SATELLITES }, () => new Vector3(0, 0, 2)) },
      uTints: { value: Array.from({ length: MAX_SATELLITES }, () => new Vector4(0, 0, 0, 0)) },
      uCyan: { value: new Color('#41e4f4') },
      uBlue: { value: new Color('#3f7dff') },
      uKey: { value: new Vector3(-0.55, 0.75, 0.62).normalize() },
      uFill: { value: new Vector3(0.85, -0.25, 0.45).normalize() },
    },
  })
}
