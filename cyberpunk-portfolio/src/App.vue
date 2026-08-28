<template>
  <div class="cyberpunk-wrapper">
    <div class="canvas-container" :style="containerStyle">
      <NavBar />
      <HeroSection />
      <ProjectsSection />
      <AboutSection />
      <FooterSection />
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted, onUnmounted } from 'vue'
import NavBar from './components/NavBar.vue'
import HeroSection from './components/HeroSection.vue'
import ProjectsSection from './components/ProjectsSection.vue'
import AboutSection from './components/AboutSection.vue'
import FooterSection from './components/FooterSection.vue'

const DESIGN_WIDTH = 1440
const scale = ref(1)

const containerStyle = computed(() => ({
  transform: `scale(${scale.value})`,
  transformOrigin: 'top center',
  width: `${DESIGN_WIDTH}px`,
}))

function updateScale() {
  const vw = window.innerWidth
  // Scale to fit width with a bit of padding, but don't go below 0.4
  scale.value = Math.max(0.4, (vw - 40) / DESIGN_WIDTH)
}

onMounted(() => {
  updateScale()
  window.addEventListener('resize', updateScale)
})

onUnmounted(() => {
  window.removeEventListener('resize', updateScale)
})
</script>

<style scoped>
.cyberpunk-wrapper {
  min-height: 100vh;
  background-color: #000000;
  display: flex;
  justify-content: center;
}

.canvas-container {
  position: relative;
  overflow: hidden;
}
</style>
