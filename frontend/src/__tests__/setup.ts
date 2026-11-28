import "@testing-library/jest-dom/vitest";
import "fake-indexeddb/auto";
import { webcrypto } from "node:crypto";
import { afterEach } from "vitest";
import { cleanup } from "@testing-library/react";

// jsdom has no WebCrypto: use Node's (same implementation the browser exposes for ECDSA P-256).
Object.defineProperty(globalThis, "crypto", { value: webcrypto, configurable: true });

afterEach(() => cleanup());
