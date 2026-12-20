"use client";
import { useEffect, useState } from "react";

const FALLBACK = "/shelter-placeholder.svg";

export default function ShelterPhoto({ shelter, className = "", alt, priority = false }) {
  const candidate = shelter?.photo_url || shelter?.image_url || shelter?.cover_image_url || shelter?.image || "";
  const [src, setSrc] = useState(candidate || FALLBACK);
  const [usingFallback, setUsingFallback] = useState(!candidate);

  useEffect(() => {
    setSrc(candidate || FALLBACK);
    setUsingFallback(!candidate);
  }, [candidate]);

  return (
    <img
      src={src}
      alt={alt || `${shelter?.name || "Shelter"} exterior`}
      className={className}
      loading={priority ? "eager" : "lazy"}
      onError={() => {
        if (!usingFallback) {
          setUsingFallback(true);
          setSrc(FALLBACK);
        }
      }}
    />
  );
}
