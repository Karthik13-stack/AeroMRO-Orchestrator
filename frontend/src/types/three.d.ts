// Type declarations for Three.js addons with .js extension imports
// Used in Aircraft3D.tsx for 3D aircraft visualization
// Note: These declarations supplement the default 'three' module exports

declare module 'three/examples/jsm/loaders/GLTFLoader' {
  export { GLTFLoader, type GLTF } from 'three/examples/jsm/loaders/GLTFLoader';
}

declare module 'three/examples/jsm/loaders/RGBELoader' {
  export { RGBELoader } from 'three/examples/jsm/loaders/RGBELoader';
}

declare module 'three/examples/jsm/pmrem/PMREMGenerator' {
  export { PMREMGenerator } from 'three/examples/jsm/pmrem/PMREMGenerator';
}

// .js extension variants
declare module 'three/addons/loaders/GLTFLoader.js' {
  export { GLTFLoader, type GLTF } from 'three/examples/jsm/loaders/GLTFLoader';
}

declare module 'three/addons/loaders/RGBELoader.js' {
  export { RGBELoader } from 'three/examples/jsm/loaders/RGBELoader';
}

declare module 'three/addons/pmrem/PMREMGenerator.js' {
  export { PMREMGenerator } from 'three/examples/jsm/pmrem/PMREMGenerator';
}