<template>
  <article class="project-card">
    <div class="card-image" />
    <div class="card-content">
      <div class="tag-row">
        <span
          v-for="(tag, idx) in tags"
          :key="idx"
          class="tag"
          :class="'tag-' + tag.color"
        >{{ tag.label }}</span>
      </div>
      <h3 class="card-title">{{ title }}</h3>
      <p class="card-desc">{{ description }}</p>
      <div class="card-footer">
        <span class="card-date">{{ date }}</span>
        <span class="card-link">&gt; VIEW_PROJECT</span>
      </div>
    </div>
  </article>
</template>

<script setup lang="ts">
defineProps<{
  title: string
  description: string
  date: string
  tags: { label: string; color: 'pink' | 'cyan' }[]
}>()
</script>

<style scoped>
.project-card {
  width: 400px;
  background-color: #0A0A12;
  border: 1px solid rgba(26, 26, 38, 0.8);
  display: flex;
  flex-direction: column;
  overflow: hidden;
  transition: all 0.3s ease;
  cursor: pointer;
  box-shadow:
    0 0 20px rgba(255, 46, 147, 0.08),
    0 0 30px rgba(0, 240, 255, 0.05);
}

.project-card:hover {
  border-color: rgba(255, 46, 147, 0.6);
  box-shadow:
    0 0 30px rgba(255, 46, 147, 0.15),
    0 0 50px rgba(0, 240, 255, 0.10);
}

.card-image {
  width: 100%;
  height: 200px;
  background: linear-gradient(
    to bottom,
    rgba(255, 46, 147, 0.15) 0%,
    rgba(0, 15, 38, 0.90) 100%
  );
}

.card-content {
  padding: 24px;
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.tag-row {
  display: flex;
  gap: 8px;
}

.tag {
  display: inline-flex;
  align-items: center;
  padding: 4px 10px;
  font-family: 'JetBrains Mono', monospace;
  font-weight: 500;
  font-size: 10px;
  letter-spacing: 2px;
}

.tag-pink {
  background-color: rgba(255, 46, 147, 0.15);
  color: #FF2E93;
}

.tag-cyan {
  background-color: rgba(0, 240, 255, 0.12);
  color: #00F0FF;
}

.card-title {
  font-family: 'JetBrains Mono', monospace;
  font-weight: 700;
  font-size: 22px;
  color: #FFFFFF;
  letter-spacing: 1px;
}

.card-desc {
  font-family: 'JetBrains Mono', monospace;
  font-weight: 400;
  font-size: 13px;
  color: #71717A;
  line-height: 20px;
}

.card-footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.card-date {
  font-family: 'JetBrains Mono', monospace;
  font-weight: 500;
  font-size: 11px;
  color: #52525B;
}

.card-link {
  font-family: 'JetBrains Mono', monospace;
  font-weight: 500;
  font-size: 11px;
  color: #00F0FF;
  letter-spacing: 1px;
  transition: color 0.3s ease;
}

.project-card:hover .card-link {
  color: #FF2E93;
}
</style>
