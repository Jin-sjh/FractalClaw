<template>
  <section class="about-section">
    <h2 class="about-title">// ABOUT_SYSTEM</h2>
    <p class="about-text">
      Full-stack developer with a passion for building at the intersection of design and technology.
      I craft digital experiences that push boundaries — from AI-driven interfaces to immersive web applications.
      Currently operating from the edge of tomorrow.
    </p>
    <div class="tech-row">
      <span v-for="(tech, i) in techStack" :key="i" class="tech-tag" :class="'tag-' + tech.color">
        {{ tech.label }}
      </span>
    </div>
  </section>
</template>

<script setup lang="ts">
const techStack = [
  { label: '[VUE3]', color: 'pink' as const },
  { label: '[NODE]', color: 'cyan' as const },
  { label: '[PYTHON]', color: 'pink' as const },
  { label: '[AI/ML]', color: 'cyan' as const },
  { label: '[RUST]', color: 'pink' as const },
]
</script>

<style scoped>
.about-section {
  width: 100%;
  height: 400px;
  padding: 95px 120px 68px;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 32px;
}

.about-title {
  font-family: 'JetBrains Mono', monospace;
  font-weight: 700;
  font-size: 28px;
  color: #FFFFFF;
  letter-spacing: 3px;
}

.about-text {
  font-family: 'JetBrains Mono', monospace;
  font-weight: 400;
  font-size: 16px;
  color: #94A3B8;
  line-height: 28px;
  text-align: center;
  max-width: 800px;
}

.tech-row {
  display: flex;
  gap: 24px;
  align-items: center;
}

.tech-tag {
  font-family: 'JetBrains Mono', monospace;
  font-weight: 500;
  font-size: 12px;
}

.tag-pink {
  color: #FF2E93;
}

.tag-cyan {
  color: #00F0FF;
}
</style>
