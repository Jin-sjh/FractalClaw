<template>
  <section class="hero-section">
    <p class="hero-tag">// FULL_STACK_DEVELOPER</p>
    <h1 class="hero-title-wrapper">
      <span class="hero-title">&gt; HELLO_WORLD</span>
      <span class="hero-glitch-cyan">&gt; HELLO_WORLD</span>
    </h1>
    <p class="hero-subtitle">Building digital experiences at the edge of tomorrow.</p>
    <button class="cta-button">
      <span>EXPLORE_WORK</span>
      <span class="cta-arrow">_&gt;&gt;</span>
    </button>
  </section>
</template>

<style scoped>
.hero-section {
  width: 100%;
  height: 720px;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 24px;
  position: relative;
  padding-left: 120px;
  padding-right: 120px;
}

.hero-tag {
  font-family: 'JetBrains Mono', monospace;
  font-weight: 500;
  font-size: 14px;
  color: #00F0FF;
  letter-spacing: 4px;
  opacity: 0.7;
}

.hero-title-wrapper {
  position: relative;
}

.hero-title {
  font-family: 'JetBrains Mono', monospace;
  font-weight: 700;
  font-size: 80px;
  color: #FF2E93;
  letter-spacing: 2px;
  text-shadow:
    0 0 80px rgba(255, 46, 147, 0.08),
    0 0 40px rgba(255, 46, 147, 0.20),
    0 0 20px rgba(255, 46, 147, 0.45),
    0 0 10px rgba(255, 46, 147, 0.70),
    0 0 4px rgba(255, 46, 147, 1.00);
  display: block;
}

.hero-glitch-cyan {
  position: absolute;
  top: -2px;
  left: 3px;
  font-family: 'JetBrains Mono', monospace;
  font-weight: 700;
  font-size: 80px;
  color: #00F0FF;
  letter-spacing: 2px;
  opacity: 0.15;
  text-shadow: 0 0 60px rgba(0, 240, 255, 0.06);
  display: block;
  pointer-events: none;
}

.hero-subtitle {
  font-family: 'JetBrains Mono', monospace;
  font-weight: 400;
  font-size: 20px;
  color: #94A3B8;
  letter-spacing: 1px;
  text-align: center;
  max-width: 600px;
}

.cta-button {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  width: 220px;
  height: 52px;
  background-color: #000000;
  border: 2px solid #FF2E93;
  cursor: pointer;
  transition: all 0.3s ease;
  box-shadow:
    inset 0 0 4px rgba(255, 46, 147, 0.15),
    0 0 16px rgba(255, 46, 147, 0.20);
}

.cta-button span:first-child {
  font-family: 'JetBrains Mono', monospace;
  font-weight: 700;
  font-size: 14px;
  color: #FF2E93;
  letter-spacing: 2px;
}

.cta-arrow {
  font-family: 'JetBrains Mono', monospace;
  font-weight: 700;
  font-size: 14px;
  color: #00F0FF;
  letter-spacing: 1px;
}

.cta-button:hover {
  background-color: rgba(255, 46, 147, 0.05);
  box-shadow:
    inset 0 0 8px rgba(255, 46, 147, 0.25),
    0 0 24px rgba(255, 46, 147, 0.35);
}
</style>
