import { act, renderHook } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { getAccessToken, setAccessToken, subscribe, useAccessToken } from "./session";

describe("session", () => {
  it("starts without a token and keeps the one it is given", () => {
    expect(getAccessToken()).toBeNull();
    setAccessToken("abc");
    expect(getAccessToken()).toBe("abc");
  });

  it("never writes the token to browser storage", () => {
    setAccessToken("abc");
    expect(localStorage.length).toBe(0);
    expect(sessionStorage.length).toBe(0);
  });

  it("notifies subscribers until they unsubscribe", () => {
    const listener = vi.fn<() => void>();
    const unsubscribe = subscribe(listener);
    setAccessToken("abc");
    unsubscribe();
    setAccessToken(null);
    expect(listener).toHaveBeenCalledOnce();
  });

  it("re-renders components when the token changes", () => {
    const { result } = renderHook(() => useAccessToken());
    expect(result.current).toBeNull();
    act(() => {
      setAccessToken("abc");
    });
    expect(result.current).toBe("abc");
  });
});
