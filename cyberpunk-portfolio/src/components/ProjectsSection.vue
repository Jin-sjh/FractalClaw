<template>
  <section class="projects-section">
    <div class="section-header">
      <h2 class="section-title">// SELECTED_WORKS</h2>
      <span class="count-badge">[06]</span>
    </div>
    <div class="card-grid">
      <ProjectCard
        v-for="(project, index) in projects"
        :key="index"
        :title="project.title"
        :description="project.description"
        :date="project.date"
        :tags="project.tags"
      />
    </div>
  </section>
</template>

<script setup lang="ts">
import ProjectCard from './ProjectCard.vue'

interface Project {
  title: string
  description: string
  date: string
  tags: { label: string; color: 'pink' | 'cyan' }[]
}

const projects: Project[] = [
  {
    title: 'Neural Dashboard',
    description: 'AI-powered real-time analytics dashboard with predictive modeling and data visualization engine.',
    date: '2025.Q4',
    tags: [
      { label: 'WEB_APP', color: 'pink' },
      { label: 'VUE3', color: 'cyan' },
    ],
  },
  {
    title: 'CryptoVault Pro',
    description: 'Decentralized wallet with multi-chain support.',
    date: '2025.Q4',
    tags: [
      { label: 'WEB_APP', color: 'pink' },
      { label: 'VUE3', color: 'cyan' },
    ],
  },
  {
    title: 'SynthWave Studio',
    description: 'Browser-based music production platform.',
    date: '2025.Q4',
    tags: [
      { label: 'WEB_APP', color: 'pink' },
      { label: 'VUE3', color: 'cyan' },
    ],
  },
  {
    title: 'HoloChat AI',
    description: 'Real-time conversational AI with multimodal understanding.',
    date: '2025.Q4',
    tags: [
      { label: 'WEB_APP', color: 'pink' },
      { label: 'VUE3', color: 'cyan' },
    ],
  },
  {
    title: 'Quantum Ledger',
    description: 'Distributed ledger for high-frequency financial transactions.',
    date: '2025.Q4',
    tags: [
      { label: 'WEB_APP', color: 'pink' },
      { label: 'VUE3', color: 'cyan' },
    ],
  },
  {
    title: 'Void Runner',
    description: 'Immersive cyberpunk game engine with ray-traced environments.',
    date: '2025.Q4',
    tags: [
      { label: 'WEB_APP', color: 'pink' },
      { label: 'VUE3', color: 'cyan' },
    ],
  },
]
</script>

<style scoped>
.projects-section {
  width: 100%;
  padding: 60px 80px;
  display: flex;
  flex-direction: column;
  gap: 48px;
}

.section-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.section-title {
  font-family: 'JetBrains Mono', monospace;
  font-weight: 700;
  font-size: 28px;
  color: #FFFFFF;
  letter-spacing: 3px;
}

.count-badge {
  font-family: 'JetBrains Mono', monospace;
  font-weight: 500;
  font-size: 14px;
  color: #00F0FF;
}

.card-grid {
  display: flex;
  flex-wrap: wrap;
  gap: 32px;
}
</style>
