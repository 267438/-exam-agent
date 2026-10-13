"use client";

import { useEffect, useSyncExternalStore } from "react";

const KEY = "theater-motion";
const EVENT = "theater-motion";

function subscribe(onChange: () => void) {
  window.addEventListener(EVENT, onChange);
  window.addEventListener("storage", onChange);
  return () => {
    window.removeEventListener(EVENT, onChange);
    window.removeEventListener("storage", onChange);
  };
}

function pausedNow() {
  return localStorage.getItem(KEY) === "off";
}

function applyMotion(paused: boolean) {
  document.documentElement.dataset.theaterMotion = paused ? "off" : "on";
  document.documentElement.dataset.theaterHidden = document.hidden ? "1" : "0";
}

export function useTheaterMotion() {
  const paused = useSyncExternalStore(subscribe, pausedNow, () => false);

  useEffect(() => {
    applyMotion(paused);
    const onHide = () => {
      document.documentElement.dataset.theaterHidden = document.hidden ? "1" : "0";
    };
    document.addEventListener("visibilitychange", onHide);
    return () => document.removeEventListener("visibilitychange", onHide);
  }, [paused]);

  function toggle() {
    localStorage.setItem(KEY, paused ? "on" : "off");
    applyMotion(!paused);
    window.dispatchEvent(new Event(EVENT));
  }

  return { paused, toggle };
}
