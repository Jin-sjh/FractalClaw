<template>
  <nav class="nav-bar">
    <div class="nav-inner">
      <span class="nav-logo">&gt; SYS.D</span>
      <div class="nav-links">
        <span class="nav-link nav-link-active">WORK</span>
        <span class="nav-link">ABOUT</span>
        <span class="nav-link">CONTACT</span>
      </div>
    </div>
    <div class="nav-divider" />
  </nav>
</template>

<style scoped>
.nav-bar {
  width: 100%;
  height: 72px;
  display: flex;
  flex-direction: column;
  background-color: transparent;
}

.nav-inner {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding-left: 60px;
  padding-right: 60px;
  height: 72px;
}

.nav-logo {
  font-family: 'JetBrains Mono', monospace;
  font-weight: 700;
  font-size: 18px;
  color: #00F0FF;
  letter-spacing: 2px;
}

.nav-links {
  display: flex;
  align-items: center;
  gap: 40px;
}

.nav-link {
  font-family: 'JetBrains Mono', monospace;
  font-weight: 500;
  font-size: 13px;
  color: #94A3B8;
  letter-spacing: 3px;
  cursor: pointer;
  transition: color 0.3s ease;
}

.nav-link:hover {
  color: #FF2E93;
}

.nav-link-active {
  color: #FF2E93;
}

.nav-divider {
  width: 100%;
  height: 1px;
  background: linear-gradient(
    to right,
    rgba(0, 0, 0, 0) 0%,
    rgba(255, 46, 147, 0.6) 30%,
    rgba(0, 240, 255, 0.6) 70%,
    rgba(0, 0, 0, 0) 100%
  );
}
</style>
