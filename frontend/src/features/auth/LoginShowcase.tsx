"use client"

import { useEffect, useState } from "react"

const slides = [
  {
    src: "/showcase/dashboard.jpg",
    label: "Dashboard",
    title: "Your energy picture at a glance",
    text: "Latest bill, units, 12-month averages and cost per unit.",
  },
  {
    src: "/showcase/analytics.jpg",
    label: "Energy Analytics",
    title: "Understand trends and costs",
    text: "Bills, consumption and cost per unit over time.",
  },
  {
    src: "/showcase/simulator.jpg",
    label: "What-If Simulator",
    title: "Test savings before you act",
    text: "See how using less electricity could change a bill.",
  },
  {
    src: "/showcase/recommendations.jpg",
    label: "Recommendations",
    title: "Coming next: recommendations",
    text: "Planned for the next phase of EnergiQ.",
  },
  {
    src: "/showcase/bills.jpg",
    label: "Bill History",
    title: "Every bill in one place",
    text: "Filter, export and download your monthly bills.",
  },
]

const INTERVAL_MS = 3800

export function LoginShowcase() {
  const [index, setIndex] = useState(0)
  const [paused, setPaused] = useState(false)
  const [reduceMotion, setReduceMotion] = useState(false)

  // Preload every small showcase screenshot once so later slides do not
  // appear blank while the browser fetches an image during the transition.
  useEffect(() => {
    slides.forEach((slide) => {
      const image = new window.Image()
      image.src = slide.src
    })
  }, [])

  useEffect(() => {
    const query = window.matchMedia("(prefers-reduced-motion: reduce)")
    setReduceMotion(query.matches)
    const onChange = () => setReduceMotion(query.matches)
    query.addEventListener("change", onChange)
    return () => query.removeEventListener("change", onChange)
  }, [])

  useEffect(() => {
    if (paused || reduceMotion) return
    const timer = window.setTimeout(
      () => setIndex((current) => (current + 1) % slides.length),
      INTERVAL_MS,
    )
    return () => window.clearTimeout(timer)
  }, [index, paused, reduceMotion])

  const active = slides[index]

  return (
    <div
      className="showcase"
      role="region"
      aria-roledescription="carousel"
      aria-label="Product preview"
      onMouseEnter={() => setPaused(true)}
      onMouseLeave={() => setPaused(false)}
      onFocus={() => setPaused(true)}
      onBlur={() => setPaused(false)}
    >
      <div className="showcase-frame">
        <div className="showcase-bar" aria-hidden="true">
          <i />
          <i />
          <i />
          <span>EnergiQ · {active.label}</span>
        </div>
        <div className="showcase-screen">
          {slides.map((slide, i) => (
            <img
              key={slide.src}
              src={slide.src}
              alt={i === index ? `${slide.label} screen preview` : ""}
              aria-hidden={i !== index}
              className={i === index ? "active" : ""}
              loading="eager"
              decoding="async"
              draggable={false}
            />
          ))}
        </div>
      </div>
      <div className="showcase-caption" aria-live="polite">
        <b>{active.title}</b>
        <span>{active.text}</span>
      </div>
      <div className="showcase-dots" role="tablist" aria-label="Choose preview">
        {slides.map((slide, i) => (
          <button
            key={slide.label}
            type="button"
            role="tab"
            aria-selected={i === index}
            aria-label={`Show ${slide.label}`}
            className={i === index ? "active" : ""}
            onClick={() => setIndex(i)}
          />
        ))}
      </div>
    </div>
  )
}
