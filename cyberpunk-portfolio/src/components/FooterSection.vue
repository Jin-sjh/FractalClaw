<template>
  <footer class="footer">
    <div class="footer-divider" />
    <p class="footer-text">&gt; SYSTEM_ONLINE // ALL_SYSTEMS_NOMINAL // ©2026</p>
    <div class="footer-links">
      <span class="footer-link">[GITHUB]</span>
      <span class="footer-link">[TWITTER]</span>
      <span class="footer-link">[LINKEDIN]</span>
    </div>
  </footer>
</template>

<style scoped>
.footer {
  width: 100%;
  height: 160px;
  padding: 48px 40px 0;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 16px;
}

.footer-divider {
  width: 1360px;
  height: 1px;
  background: linear-gradient(
    to right,
    rgba(0, 0, 0, 0) 0%,
    rgba(255, 46, 147, 0.40) 50%,
    rgba(0, 0, 0, 0) 100%
  );
}

.footer-text {
  font-family: 'JetBrains Mono', monospace;
  font-weight: 400;
  font-size: 12px;
  color: #3F3F46;
  letter-spacing: 2px;
}

.footer-links {
  display: flex;
  gap: 24px;
}

.footer-link {
  font-family: 'JetBrains Mono', monospace;
  font-weight: 500;
  font-size: 11px;
  color: #52525B;
  cursor: pointer;
  transition: color 0.3s ease;
}

.footer-link:hover {
  color: #00F0FF;
}
</style>
