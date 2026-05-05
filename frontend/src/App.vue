<template>
  <header class="topbar">
    <div>
      <div class="brand">Seedance Workflow</div>
      <div class="subtitle">多供应商视频生成工作台</div>
    </div>
    <nav class="tabs" aria-label="主导航">
      <button :class="{ active: view === 'generate' }" @click="view = 'generate'">生成</button>
      <button :class="{ active: view === 'history' }" @click="openHistory">历史</button>
      <button :class="{ active: view === 'providers' }" @click="openProviders">供应商</button>
    </nav>
  </header>

  <main v-if="view === 'generate'" class="layout">
    <section class="panel composer">
      <div class="panel-head">
        <h1>视频生成</h1>
        <span v-if="activeProvider" class="badge">{{ activeProvider.type }}</span>
      </div>

      <div class="grid two">
        <label class="field">
          <span>供应商</span>
          <select v-model.number="form.provider_id" @change="syncProviderSelection">
            <option v-for="provider in enabledProviders" :key="provider.id" :value="provider.id">
              {{ provider.name }}
            </option>
          </select>
        </label>

        <label class="field">
          <span>模型</span>
          <select v-model="form.model">
            <option v-for="model in providerModels" :key="model" :value="model">
              {{ model }}
            </option>
          </select>
        </label>
      </div>

      <label class="field">
        <span>提示词</span>
        <textarea
          v-model="form.prompt"
          rows="6"
          placeholder="描述你想生成的视频画面、运动、风格和镜头节奏"
        ></textarea>
      </label>

      <div class="field">
        <div class="field-row">
          <span>时长</span>
          <strong>{{ form.duration }}s</strong>
        </div>
        <input
          v-model.number="form.duration"
          type="range"
          :min="durationMin"
          :max="durationMax"
          :step="durationStep"
        />
        <div class="range-meta">
          <span>{{ durationMin }}s</span>
          <span>{{ durationMax }}s</span>
        </div>
      </div>

      <details class="advanced" open>
        <summary>高级参数</summary>
        <div class="grid two">
          <label v-if="ratioOptions.length" class="field">
            <span>画幅比例</span>
            <select v-model="advanced.ratio">
              <option value="">默认</option>
              <option v-for="ratio in ratioOptions" :key="ratio" :value="ratio">{{ ratio }}</option>
            </select>
          </label>
          <label v-if="resolutionOptions.length" class="field">
            <span>分辨率</span>
            <select v-model="advanced.resolution">
              <option value="">默认</option>
              <option v-for="resolution in resolutionOptions" :key="resolution" :value="resolution">
                {{ resolution }}
              </option>
            </select>
          </label>
        </div>

        <div v-if="supportsSeed || supportsGenerateAudio || supportsWatermark" class="grid three">
          <label v-if="supportsSeed" class="field">
            <span>Seed</span>
            <input v-model="advanced.seed" type="number" placeholder="留空随机" />
          </label>
          <label v-if="supportsGenerateAudio" class="check inline">
            <input v-model="advanced.generate_audio" type="checkbox" />
            <span>生成音频</span>
          </label>
          <label v-if="supportsWatermark" class="check inline">
            <input v-model="advanced.watermark" type="checkbox" />
            <span>添加水印</span>
          </label>
        </div>

        <label v-if="supportsReturnLastFrame" class="check">
          <input v-model="advanced.return_last_frame" type="checkbox" />
          <span>返回尾帧</span>
        </label>

        <label v-if="generationModes.length" class="field">
          <span>生成模式</span>
          <select v-model="advanced.yobox_mode">
            <option v-for="mode in generationModes" :key="mode" :value="mode">
              {{ modeLabel(mode) }}
            </option>
          </select>
        </label>

        <label v-if="supportsReferenceMode" class="field">
          <span>参考模式</span>
          <input v-model="advanced.reference_mode" placeholder="默认全能参考" />
        </label>

      </details>

      <div class="upload-grid">
        <div class="upload-block" :class="{ disabled: !supportsImageRef }">
          <label class="upload-zone">
            <span class="upload-title">参考图（可多选 / 多次追加）</span>
            <small>{{ supportsImageRef ? 'jpeg/png/webp/bmp/tiff/gif，单张 < 30 MB，最多 9 张' : '当前供应商暂未支持' }}</small>
            <input
              class="file-input"
              type="file"
              accept="image/jpeg,image/png,image/webp,image/bmp,image/tiff,image/gif"
              multiple
              :disabled="!supportsImageRef"
              @change="onFiles($event, 'images')"
            />
            <span class="upload-control">
              <span class="upload-action">选择文件</span>
              <span class="upload-state">{{ imageFiles.length ? `已选择 ${imageFiles.length} 个文件` : '未选择文件' }}</span>
            </span>
          </label>
          <ul v-if="imageFiles.length" class="file-list">
            <li v-for="(file, index) in imageFiles" :key="`${file.name}-${file.size}-${index}`">
              <span>{{ file.name }}</span>
              <small>{{ formatBytes(file.size) }}</small>
              <button type="button" @click="removeFile('images', index)">移除</button>
            </li>
          </ul>
        </div>

        <div class="upload-block" :class="{ disabled: !supportsVideoRef }">
          <label class="upload-zone">
            <span class="upload-title">参考视频（可多选 / 多次追加）</span>
            <small>{{ supportsVideoRef ? 'mp4/mov，单个 < 50 MB，最多 3 个' : '当前供应商暂未支持' }}</small>
            <input
              class="file-input"
              type="file"
              accept="video/mp4,video/quicktime,.mp4,.mov"
              multiple
              :disabled="!supportsVideoRef"
              @change="onFiles($event, 'videos')"
            />
            <span class="upload-control">
              <span class="upload-action">选择文件</span>
              <span class="upload-state">{{ videoFiles.length ? `已选择 ${videoFiles.length} 个文件` : '未选择文件' }}</span>
            </span>
          </label>
          <ul v-if="videoFiles.length" class="file-list">
            <li v-for="(file, index) in videoFiles" :key="`${file.name}-${file.size}-${index}`">
              <span>{{ file.name }}</span>
              <small>{{ formatBytes(file.size) }}<template v-if="videoDurationFor(file)"> · {{ formatSeconds(videoDurationFor(file)) }}</template></small>
              <button type="button" @click="removeFile('videos', index)">移除</button>
            </li>
          </ul>
        </div>
      </div>

      <div class="actions">
        <button class="primary" :disabled="generating || !canGenerate" @click="generate">
          {{ generating ? '提交中...' : '生成视频' }}
        </button>
        <button :disabled="previewing || !canGenerate" @click="previewGenerate">
          {{ previewing ? '预览中...' : '预览请求' }}
        </button>
        <button @click="resetForm">清空</button>
      </div>

      <details v-if="requestPreview" class="preview-box" open>
        <summary>请求预览</summary>
        <pre>{{ pretty(requestPreview) }}</pre>
      </details>

      <p v-if="activeProvider?.type === 'bytefor'" class="notice">
        bytefor 默认走 OpenAI 兼容接口 /v1/images/generations；如需原生接口，可在 extra JSON 设置 {"api_style":"native"}。
      </p>
      <p v-if="activeProvider?.type === 'volcengine'" class="notice">
        seedance 2.0 不支持直接上传含有真人人脸的参考图/视频；任务数据和视频 URL 仅保留 24 小时，请及时保存结果。
      </p>
      <p v-if="needsPublicBaseUrl && !hasPublicBaseUrl" class="notice">
        {{ publicBaseUrlNotice }}
      </p>
    </section>

    <section class="results">
      <div class="section-head">
        <h2>结果列表</h2>
        <button @click="refreshTasks">刷新</button>
      </div>
      <article v-for="task in recentTasks" :key="task.id" class="task-card">
        <div class="task-main">
          <div>
            <div class="task-title">#{{ task.id }} · {{ task.provider_name }}</div>
            <p>{{ task.prompt }}</p>
            <div class="meta">
              <span>{{ task.model }}</span>
              <span>{{ task.duration }}s</span>
              <span :class="['status', task.status]">{{ statusText(task.status) }}</span>
              <span v-if="task.progress !== null && task.progress !== undefined">{{ task.progress }}%</span>
            </div>
          </div>
          <div class="download-group">
            <a v-if="task.video_url && !task.asset_expired" class="download" :href="`/api/tasks/${task.id}/download`">下载视频</a>
            <a
              v-if="task.last_frame_url && !task.asset_expired"
              class="download secondary"
              :href="`/api/tasks/${task.id}/last-frame/download`"
            >
              下载尾帧
            </a>
            <span v-if="task.asset_expired" class="expired">文件已过期</span>
          </div>
        </div>
        <div v-if="!isTerminal(task.status)" class="progress">
          <span :style="{ width: `${task.progress || 8}%` }"></span>
        </div>
        <video v-if="task.video_url" :src="task.video_url" controls preload="metadata"></video>
        <p v-if="task.error_message" class="error">{{ task.error_message }}</p>
        <details>
          <summary>详情</summary>
          <pre>{{ pretty(task) }}</pre>
        </details>
      </article>
      <div v-if="recentTasks.length === 0" class="empty">暂无任务</div>
    </section>
  </main>

  <main v-if="view === 'history'" class="layout single">
    <section class="panel">
      <div class="section-head">
        <h1>历史记录</h1>
        <div class="filters">
          <select v-model="historyStatus" @change="refreshTasks">
            <option value="">全部</option>
            <option value="pending">等待中</option>
            <option value="running">运行中</option>
            <option value="succeeded">成功</option>
            <option value="failed">失败</option>
          </select>
          <button @click="refreshTasks">刷新</button>
        </div>
      </div>
      <table class="data-table">
        <thead>
          <tr>
            <th>ID</th>
            <th>供应商</th>
            <th>模型</th>
            <th>时长</th>
            <th>状态</th>
            <th>创建时间</th>
            <th>操作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="task in tasks" :key="task.id">
            <td>#{{ task.id }}</td>
            <td>{{ task.provider_name }}</td>
            <td>{{ task.model }}</td>
            <td>{{ task.duration }}s</td>
            <td><span :class="['status', task.status]">{{ statusText(task.status) }}</span></td>
            <td>{{ task.created_at }}</td>
            <td>
              <a v-if="task.video_url && !task.asset_expired" :href="`/api/tasks/${task.id}/download`">下载视频</a>
              <a
                v-if="task.last_frame_url && !task.asset_expired"
                :href="`/api/tasks/${task.id}/last-frame/download`"
              >
                下载尾帧
              </a>
              <span v-if="task.asset_expired">文件已过期</span>
              <span v-else>-</span>
            </td>
          </tr>
        </tbody>
      </table>
      <div v-if="tasks.length === 0" class="empty">暂无历史</div>
    </section>
  </main>

  <main v-if="view === 'providers'" class="layout providers-page">
    <section class="panel">
      <div class="section-head">
        <h1>供应商配置</h1>
        <button class="primary" @click="newProvider">新增供应商</button>
      </div>
      <div class="provider-list">
        <article v-for="provider in providers" :key="provider.id" class="provider-row">
          <div>
            <div class="task-title">{{ provider.name }}</div>
            <div class="meta">
              <span>{{ provider.type }}</span>
              <span>{{ provider.base_url }}</span>
              <span>{{ keyLabel(provider) }}</span>
              <span :class="provider.enabled ? 'ok' : 'muted'">{{ provider.enabled ? '启用' : '禁用' }}</span>
            </div>
            <div class="cap-line">
              <span>图: {{ provider.capabilities.supports_image_ref ? '支持' : '不支持' }}</span>
              <span>视频: {{ provider.capabilities.supports_video_ref ? '支持' : '不支持' }}</span>
              <span>音频: {{ provider.capabilities.supports_audio_ref ? '支持 URL' : '不支持' }}</span>
              <span>时长: {{ provider.capabilities.duration_min }}-{{ provider.capabilities.duration_max }}s</span>
            </div>
          </div>
          <div class="row-actions">
            <button @click="testProvider(provider)">测试</button>
            <button @click="editProvider(provider)">编辑</button>
            <button class="danger" @click="deleteProvider(provider)">删除</button>
          </div>
        </article>
      </div>
    </section>

    <section v-if="editing" class="panel editor">
      <div class="section-head">
        <h2>{{ editing.id ? '编辑供应商' : '新增供应商' }}</h2>
        <button @click="editing = null">关闭</button>
      </div>
      <div class="grid two">
        <label class="field">
          <span>名称</span>
          <input v-model="editing.name" />
        </label>
        <label class="field">
          <span>接入驱动</span>
          <input
            v-model.trim="editing.type"
            list="provider-type-options"
            placeholder="例如 volcengine / yobox / bytefor / custom_provider"
            @change="applyProviderDefaults"
          />
          <datalist id="provider-type-options">
            <option v-for="option in providerTypeOptions" :key="option.value" :value="option.value">
              {{ option.label }}
            </option>
          </datalist>
          <small class="field-help">可选择内置模板，也可输入新的 driver type；没有对应后端 driver 时配置可保存，但生成会提示 driver 未实现。</small>
        </label>
      </div>
      <label class="field">
        <span>Base URL</span>
        <input v-model="editing.base_url" />
      </label>
      <label class="field">
        <span>API Key</span>
        <input v-model="editing.api_key" :placeholder="editing.id ? '留空则保留原 Key' : ''" autocomplete="off" />
      </label>
      <label class="field">
        <span>模型列表</span>
        <textarea v-model="editing.models_text" rows="4" placeholder="一行一个模型 ID"></textarea>
      </label>
      <label class="field">
        <span>extra JSON</span>
        <textarea v-model="editing.extra_text" rows="5" placeholder='{"public_base_url":"https://your-domain.example"}'></textarea>
      </label>
      <label class="check">
        <input v-model="editing.enabled" type="checkbox" />
        <span>启用</span>
      </label>
      <div class="actions">
        <button class="primary" @click="saveProvider">保存</button>
        <button @click="editing = null">取消</button>
      </div>
    </section>
  </main>

  <div v-if="toast" class="toast">{{ toast }}</div>
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, reactive, ref } from 'vue';

const providerDefaults = {
  mock: {
    name: 'Mock Provider',
    base_url: 'mock://local',
    models: ['mock-seedance-2.0'],
  },
  volcengine: {
    name: '火山引擎官方',
    base_url: 'https://ark.cn-beijing.volces.com/api/v3',
    models: ['doubao-seedance-2-0-260128', 'doubao-seedance-2-0-fast-260128'],
  },
  yobox: {
    name: 'yobox',
    base_url: 'https://api.yoboxai.com',
    models: ['seedance-2-official2', 'seedance-2-official2-fast'],
    extra: { query_model_prefix: 'sora-2-pro' },
  },
  bytefor: {
    name: 'bytefor',
    base_url: 'https://api.bytefor.com',
    models: ['seedance-2.0-fast', 'seedance-2.0'],
  },
};

const defaultProviderType = 'volcengine';
const productionProviderTypes = ['volcengine', 'yobox', 'bytefor'];
const providerTypeLabels = {
  volcengine: '火山引擎官方',
  yobox: 'yobox',
  bytefor: 'bytefor',
  mock: 'mock（仅开发调试）',
};
const terminalStatuses = new Set(['succeeded', 'failed', 'canceled', 'expired']);
const maxImageCount = 9;
const maxVideoCount = 3;
const maxAudioCount = 3;
const maxImageBytes = 30 * 1024 * 1024;
const maxVideoBytes = 50 * 1024 * 1024;
const allowedImageTypes = new Set(['image/jpeg', 'image/png', 'image/webp', 'image/bmp', 'image/tiff', 'image/gif']);
const allowedVideoTypes = new Set(['video/mp4', 'video/quicktime']);

const view = ref('generate');
const providers = ref([]);
const tasks = ref([]);
const historyStatus = ref('');
const imageFiles = ref([]);
const videoFiles = ref([]);
const videoFileInfo = ref([]);
const generating = ref(false);
const previewing = ref(false);
const editing = ref(null);
const toast = ref('');
const toastTimer = ref(null);
const poller = ref(null);
const requestPreview = ref(null);

const form = reactive({
  provider_id: null,
  model: '',
  prompt: '',
  duration: 5,
});

const advanced = reactive({
  ratio: '16:9',
  resolution: '',
  seed: '',
  watermark: false,
  generate_audio: false,
  return_last_frame: false,
  yobox_mode: 'auto',
  reference_mode: '',
});

const enabledProviders = computed(() => providers.value.filter((provider) => provider.enabled));
const providerTypeOptions = computed(() => {
  const types = [...productionProviderTypes, ...providers.value.map((provider) => provider.type)];
  if (editing.value?.type === 'mock') types.push('mock');
  return [...new Set(types)].map((type) => ({ value: type, label: providerTypeLabels[type] || type }));
});
const activeProvider = computed(() => providers.value.find((provider) => provider.id === form.provider_id) || null);
const activeCaps = computed(
  () =>
    activeProvider.value?.capabilities || {
      supports_image_ref: false,
      supports_video_ref: false,
      supports_audio_ref: false,
      duration_min: 4,
      duration_max: 15,
      duration_step: 1,
      ratios: [],
      resolutions: [],
      supports_seed: false,
      supports_watermark: false,
      supports_generate_audio: false,
      supports_return_last_frame: false,
      supports_reference_mode: false,
      generation_modes: [],
      models: [],
    },
);
const providerModels = computed(() => activeCaps.value.models || []);
const durationMin = computed(() => activeCaps.value.duration_min || 4);
const durationMax = computed(() => activeCaps.value.duration_max || 15);
const durationStep = computed(() => activeCaps.value.duration_step || 1);
const referenceVideoDuration = computed(() =>
  videoFiles.value.reduce((total, file) => total + (videoDurationFor(file) || 0), 0),
);
const referenceVideoDurationCeil = computed(() => Math.ceil(referenceVideoDuration.value));
const ratioOptions = computed(() => activeCaps.value.ratios || []);
const resolutionOptions = computed(() => activeCaps.value.resolutions || []);
const supportsImageRef = computed(() => !!activeCaps.value.supports_image_ref);
const supportsVideoRef = computed(() => !!activeCaps.value.supports_video_ref);
const supportsAudioRef = computed(() => !!activeCaps.value.supports_audio_ref);
const supportsSeed = computed(() => !!activeCaps.value.supports_seed);
const supportsWatermark = computed(() => !!activeCaps.value.supports_watermark);
const supportsGenerateAudio = computed(() => !!activeCaps.value.supports_generate_audio);
const supportsReturnLastFrame = computed(() => !!activeCaps.value.supports_return_last_frame);
const supportsReferenceMode = computed(() => !!activeCaps.value.supports_reference_mode);
const generationModes = computed(() => activeCaps.value.generation_modes || []);
const canGenerate = computed(() => !!form.provider_id && !!form.model && form.prompt.trim().length > 0);
const recentTasks = computed(() =>
  tasks.value.filter((task) => task.status !== 'expired' && !task.asset_expired).slice(0, 8),
);
const currentPublicBaseUrl = computed(() => {
  const provider = providers.value.find((item) => item.extra?.public_base_url);
  return provider?.extra?.public_base_url || '';
});
const needsPublicBaseUrl = computed(() => {
  if (activeProvider.value?.type === 'volcengine') {
    return videoFiles.value.length > 0;
  }
  if (activeProvider.value?.type === 'yobox') {
    return imageFiles.value.length > 0 || videoFiles.value.length > 0;
  }
  if (activeProvider.value?.type === 'bytefor') {
    return imageFiles.value.length > 0 || videoFiles.value.length > 0;
  }
  return false;
});
const hasPublicBaseUrl = computed(() => !!activeProvider.value?.extra?.public_base_url);
const publicBaseUrlNotice = computed(() => {
  if (activeProvider.value?.type === 'volcengine') {
    return '火山的本地参考视频需要公网 URL；请先运行 refs tunnel 自动写入 public_base_url，或改用高级参数里的公网视频 URL。';
  }
  if (activeProvider.value?.type === 'yobox') {
    return 'yobox 的本地参考图/视频需要公网 URL；请先运行 refs tunnel 自动写入 public_base_url，或改用高级参数里的公网素材 URL。';
  }
  if (activeProvider.value?.type === 'bytefor') {
    return 'bytefor 的本地参考图/视频需要公网 URL；请先运行 refs tunnel 自动写入 public_base_url，或改用高级参数里的公网素材 URL。';
  }
  return '当前供应商的本地参考素材需要 public_base_url，或改用公网素材 URL。';
});

onMounted(async () => {
  await loadProviders();
  await refreshTasks();
  poller.value = window.setInterval(pollRunningTasks, 2500);
});

onBeforeUnmount(() => {
  if (poller.value) window.clearInterval(poller.value);
});

async function api(path, options = {}) {
  const response = await fetch(path, {
    headers: options.body instanceof FormData ? undefined : { 'Content-Type': 'application/json' },
    ...options,
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const detail = data.detail || data;
    const message = typeof detail === 'string' ? detail : detail.message || '请求失败';
    throw new Error(message);
  }
  return data;
}

async function loadProviders() {
  providers.value = await api('/api/providers');
  if (!form.provider_id && enabledProviders.value.length > 0) {
    form.provider_id = enabledProviders.value[0].id;
  }
  syncProviderSelection();
}

function syncProviderSelection() {
  const models = providerModels.value;
  if (!models.includes(form.model)) {
    form.model = models[0] || '';
  }
  form.duration = Math.min(durationMax.value, Math.max(durationMin.value, form.duration));
  if (!supportsImageRef.value) imageFiles.value = [];
  if (!supportsVideoRef.value) {
    videoFiles.value = [];
    videoFileInfo.value = [];
  }
  if (!ratioOptions.value.includes(advanced.ratio)) advanced.ratio = '';
  if (!resolutionOptions.value.includes(advanced.resolution)) advanced.resolution = '';
  if (!supportsSeed.value) advanced.seed = '';
  if (!supportsGenerateAudio.value) advanced.generate_audio = false;
  if (!supportsWatermark.value) advanced.watermark = false;
  if (!supportsReturnLastFrame.value) advanced.return_last_frame = false;
  if (!supportsReferenceMode.value) advanced.reference_mode = '';
  if (generationModes.value.length === 0) advanced.yobox_mode = 'auto';
  if (generationModes.value.length > 0 && !generationModes.value.includes(advanced.yobox_mode)) {
    advanced.yobox_mode = generationModes.value[0];
  }
}

async function refreshTasks() {
  const query = historyStatus.value ? `?status=${encodeURIComponent(historyStatus.value)}` : '';
  tasks.value = await api(`/api/tasks${query}`);
}

async function pollRunningTasks() {
  const running = tasks.value.filter((task) => !terminalStatuses.has(task.status));
  if (running.length === 0) return;
  const updates = await Promise.all(running.map((task) => api(`/api/tasks/${task.id}`).catch(() => null)));
  updates.filter(Boolean).forEach((updated) => {
    const index = tasks.value.findIndex((task) => task.id === updated.id);
    if (index >= 0) tasks.value.splice(index, 1, updated);
  });
}

async function onFiles(event, kind) {
  const incoming = Array.from(event.target.files || []);
  const existing = kind === 'images' ? imageFiles.value : videoFiles.value;
  const merged = mergeFiles(existing, incoming);
  const error = validateSelectedFiles(merged, kind);
  if (error) {
    showToast(error);
    event.target.value = '';
    return;
  }
  if (kind === 'images') imageFiles.value = merged;
  if (kind === 'videos') {
    videoFiles.value = merged;
    await updateVideoFileInfo(merged);
    alignDurationWithReferenceVideos();
  }
  event.target.value = '';
}

function mergeFiles(existing, incoming) {
  const seen = new Set(existing.map((file) => `${file.name}|${file.size}`));
  const merged = [...existing];
  for (const file of incoming) {
    const key = `${file.name}|${file.size}`;
    if (!seen.has(key)) {
      merged.push(file);
      seen.add(key);
    }
  }
  return merged;
}

function removeFile(kind, index) {
  if (kind === 'images') {
    imageFiles.value = imageFiles.value.filter((_, i) => i !== index);
  } else if (kind === 'videos') {
    videoFiles.value = videoFiles.value.filter((_, i) => i !== index);
    videoFileInfo.value = videoFileInfo.value.filter((info) =>
      videoFiles.value.some((file) => fileKey(file) === info.key),
    );
  }
}

async function uploadFiles(files) {
  const ids = [];
  for (const file of files) {
    const formData = new FormData();
    formData.append('file', file);
    const saved = await api('/api/files', { method: 'POST', body: formData });
    ids.push(saved.id);
  }
  return ids;
}

async function generate() {
  if (!canGenerate.value) return;
  if (!supportsImageRef.value && imageFiles.value.length > 0) {
    showToast('当前供应商暂未支持参考图');
    return;
  }
  if (!supportsVideoRef.value && videoFiles.value.length > 0) {
    showToast('当前供应商暂未支持参考视频');
    return;
  }
  const validationMessage = validateBeforeGenerate();
  if (validationMessage) {
    showToast(validationMessage);
    return;
  }
  if (needsPublicBaseUrl.value && !hasPublicBaseUrl.value) {
    showToast(`${activeProvider.value?.name || '当前供应商'} 的本地参考素材需要先配置 public_base_url，或改用公网素材 URL`);
    return;
  }
  generating.value = true;
  try {
    const imageIds = await uploadFiles(imageFiles.value);
    const videoIds = await uploadFiles(videoFiles.value);
    const task = await api('/api/generate', {
      method: 'POST',
      body: JSON.stringify({
        provider_id: form.provider_id,
        model: form.model,
        prompt: form.prompt,
        duration: form.duration,
        image_file_ids: imageIds,
        video_file_ids: videoIds,
        extra_params: buildExtraParams(),
      }),
    });
    tasks.value.unshift(task);
    showToast('任务已提交');
  } catch (error) {
    showToast(error.message);
  } finally {
    generating.value = false;
  }
}

async function previewGenerate() {
  if (!canGenerate.value) return;
  const validationMessage = validateBeforeGenerate();
  if (validationMessage) {
    showToast(validationMessage);
    return;
  }
  if (needsPublicBaseUrl.value && !hasPublicBaseUrl.value) {
    showToast(`${activeProvider.value?.name || '当前供应商'} 的本地参考素材需要先配置 public_base_url，或改用公网素材 URL`);
    return;
  }
  previewing.value = true;
  try {
    const imageIds = await uploadFiles(imageFiles.value);
    const videoIds = await uploadFiles(videoFiles.value);
    requestPreview.value = await api('/api/generate/preview', {
      method: 'POST',
      body: JSON.stringify({
        provider_id: form.provider_id,
        model: form.model,
        prompt: form.prompt,
        duration: form.duration,
        image_file_ids: imageIds,
        video_file_ids: videoIds,
        extra_params: buildExtraParams(),
      }),
    });
    showToast('请求预览已生成，未提交供应商');
  } catch (error) {
    showToast(error.message);
  } finally {
    previewing.value = false;
  }
}

function resetForm() {
  form.prompt = '';
  form.duration = 5;
  imageFiles.value = [];
  videoFiles.value = [];
  videoFileInfo.value = [];
  requestPreview.value = null;
  advanced.ratio = '16:9';
  advanced.resolution = '';
  advanced.seed = '';
  advanced.watermark = false;
  advanced.generate_audio = false;
  advanced.return_last_frame = false;
  advanced.yobox_mode = 'auto';
  advanced.reference_mode = '';
  syncProviderSelection();
}

function openHistory() {
  view.value = 'history';
  refreshTasks();
}

function openProviders() {
  view.value = 'providers';
  loadProviders();
}

function newProvider() {
  const defaults = providerDefaults[defaultProviderType];
  editing.value = {
    id: null,
    type: defaultProviderType,
    name: defaults.name,
    base_url: defaults.base_url,
    api_key: '',
    enabled: true,
    models_text: defaults.models.join('\n'),
    extra_text: JSON.stringify(providerExtraDefaults(defaultProviderType), null, 2),
  };
}

function editProvider(provider) {
  editing.value = {
    id: provider.id,
    type: provider.type,
    name: provider.name,
    base_url: provider.base_url,
    api_key: '',
    enabled: provider.enabled,
    models_text: (provider.models || []).join('\n'),
    extra_text: JSON.stringify(provider.extra || {}, null, 2),
  };
}

function applyProviderDefaults() {
  const defaults = providerDefaults[editing.value.type];
  if (!defaults) {
    editing.value.extra_text = JSON.stringify(mergePublicBaseUrl(readEditingExtra()), null, 2);
    return;
  }
  if (!editing.value.id) editing.value.name = defaults.name;
  editing.value.base_url = defaults.base_url;
  editing.value.models_text = defaults.models.join('\n');
  editing.value.extra_text = JSON.stringify(providerExtraDefaults(editing.value.type), null, 2);
}

function providerExtraDefaults(type) {
  const defaults = providerDefaults[type] || providerDefaults[defaultProviderType];
  const extra = { ...(defaults.extra || {}) };
  return mergePublicBaseUrl(extra, type);
}

function mergePublicBaseUrl(extra, type = editing.value?.type) {
  const next = { ...(extra || {}) };
  if (type !== 'mock' && currentPublicBaseUrl.value && !next.public_base_url) next.public_base_url = currentPublicBaseUrl.value;
  return next;
}

function readEditingExtra() {
  try {
    return editing.value?.extra_text?.trim() ? JSON.parse(editing.value.extra_text) : {};
  } catch {
    return {};
  }
}

async function saveProvider() {
  try {
    const extra = editing.value.extra_text.trim() ? JSON.parse(editing.value.extra_text) : {};
    const payload = {
      name: editing.value.name,
      type: editing.value.type,
      base_url: editing.value.base_url,
      api_key: editing.value.api_key || null,
      enabled: editing.value.enabled,
      models: editing.value.models_text
        .split(/\r?\n/)
        .map((item) => item.trim())
        .filter(Boolean),
      extra,
    };
    if (editing.value.id) {
      await api(`/api/providers/${editing.value.id}`, {
        method: 'PUT',
        body: JSON.stringify(payload),
      });
    } else {
      await api('/api/providers', {
        method: 'POST',
        body: JSON.stringify(payload),
      });
    }
    editing.value = null;
    await loadProviders();
    showToast('供应商已保存');
  } catch (error) {
    showToast(error.message);
  }
}

async function deleteProvider(provider) {
  if (!window.confirm(`删除供应商 ${provider.name}？`)) return;
  try {
    await api(`/api/providers/${provider.id}`, { method: 'DELETE' });
    await loadProviders();
    await refreshTasks();
    showToast('供应商已删除');
  } catch (error) {
    showToast(error.message);
  }
}

async function testProvider(provider) {
  try {
    const result = await api(`/api/providers/${provider.id}/test`, { method: 'POST' });
    showToast(result.message || (result.ok ? '测试通过' : '测试失败'));
  } catch (error) {
    showToast(error.message);
  }
}

function showToast(message) {
  toast.value = message;
  window.clearTimeout(toastTimer.value);
  toastTimer.value = window.setTimeout(() => {
    toast.value = '';
  }, 2800);
}

function statusText(status) {
  const map = {
    pending: '等待中',
    running: '运行中',
    succeeded: '成功',
    failed: '失败',
    canceled: '已取消',
    expired: '已过期',
  };
  return map[status] || status;
}

function modeLabel(mode) {
  const map = {
    auto: '自动',
    text_to_video: '文生视频',
    image_to_video: '图生视频',
    first_last_frame: '首尾帧',
    multi_ref: '多参考',
  };
  return map[mode] || mode;
}

function isTerminal(status) {
  return terminalStatuses.has(status);
}

function pretty(value) {
  return JSON.stringify(value, null, 2);
}

function formatBytes(bytes) {
  if (!bytes) return '0 B';
  const units = ['B', 'KB', 'MB', 'GB'];
  let value = bytes;
  let index = 0;
  while (value >= 1024 && index < units.length - 1) {
    value /= 1024;
    index += 1;
  }
  return `${value.toFixed(value < 10 && index > 0 ? 1 : 0)} ${units[index]}`;
}

function formatSeconds(seconds) {
  return `${seconds.toFixed(seconds % 1 >= 0.05 ? 1 : 0)}s`;
}

function keyLabel(provider) {
  if (!provider.api_key_masked) return '未配置 Key';
  if (provider.api_key_source === 'env') return `${provider.api_key_masked} (.env)`;
  return provider.api_key_masked;
}

function buildExtraParams() {
  const params = {};
  if (supportsWatermark.value) params.watermark = advanced.watermark;
  if (supportsGenerateAudio.value) params.generate_audio = advanced.generate_audio;
  if (supportsReturnLastFrame.value) params.return_last_frame = advanced.return_last_frame;
  if (ratioOptions.value.length && advanced.ratio) params.ratio = advanced.ratio;
  if (resolutionOptions.value.length && advanced.resolution) params.resolution = advanced.resolution;
  if (supportsSeed.value && advanced.seed !== '') params.seed = Number(advanced.seed);
  if (supportsReferenceMode.value && advanced.reference_mode.trim()) {
    params.reference_mode = advanced.reference_mode.trim();
  }

  if (generationModes.value.length > 0) params.yobox_mode = advanced.yobox_mode;
  return params;
}

function validateSelectedFiles(files, kind) {
  if (kind === 'images') {
    if (files.length > maxImageCount) return `seedance 2.0 最多支持 ${maxImageCount} 张参考图`;
    const invalidType = files.find((file) => !allowedImageTypes.has(file.type));
    if (invalidType) return '图片仅支持 jpeg/png/webp/bmp/tiff/gif';
    const tooLarge = files.find((file) => file.size > maxImageBytes);
    if (tooLarge) return '单张图片不能超过 30 MB';
  }
  if (kind === 'videos') {
    if (files.length > maxVideoCount) return `seedance 2.0 最多支持 ${maxVideoCount} 个参考视频`;
    const invalidType = files.find((file) => !isSupportedVideo(file));
    if (invalidType) return '视频仅支持 mp4/mov';
    const tooLarge = files.find((file) => file.size > maxVideoBytes);
    if (tooLarge) return '单个视频不能超过 50 MB';
  }
  return '';
}

function validateBeforeGenerate() {
  const imageUrlCount = 0;
  const videoUrlCount = 0;
  const audioUrlCount = 0;
  if (advanced.ratio && ratioOptions.value.length > 0 && !ratioOptions.value.includes(advanced.ratio)) {
    return '当前供应商不支持该画幅比例';
  }
  if (advanced.resolution && resolutionOptions.value.length > 0 && !resolutionOptions.value.includes(advanced.resolution)) {
    return '当前供应商不支持该分辨率';
  }
  if (!supportsImageRef.value && imageFiles.value.length + imageUrlCount > 0) {
    return '当前供应商暂未支持参考图';
  }
  if (!supportsVideoRef.value && videoFiles.value.length + videoUrlCount > 0) {
    return '当前供应商暂未支持参考视频';
  }
  if (!supportsAudioRef.value && audioUrlCount > 0) {
    return '当前供应商暂未支持参考音频';
  }
  if (imageFiles.value.length + imageUrlCount > maxImageCount) {
    return `seedance 2.0 最多支持 ${maxImageCount} 张参考图`;
  }
  if (videoFiles.value.length + videoUrlCount > maxVideoCount) {
    return `seedance 2.0 最多支持 ${maxVideoCount} 个参考视频`;
  }
  if (audioUrlCount > maxAudioCount) {
    return `seedance 2.0 最多支持 ${maxAudioCount} 段参考音频 URL`;
  }
  if (activeProvider.value?.type === 'yobox') {
    const totalImages = imageFiles.value.length + imageUrlCount;
    const totalVideos = videoFiles.value.length + videoUrlCount;
    const totalRefs = totalImages + totalVideos + audioUrlCount;
    const mode = advanced.yobox_mode;
    if (form.duration < 5) {
      return 'yobox 生成时长需要在 5-15 秒之间';
    }
    if (totalVideos > 0 && referenceVideoDurationCeil.value > form.duration) {
      return `yobox 输出时长不能短于参考视频总时长，请设置为 ${referenceVideoDurationCeil.value}s 或更长`;
    }
    if (totalVideos > 0 && referenceVideoDuration.value > 15) {
      return 'yobox 参考视频总时长不能超过 15 秒';
    }
    if (mode === 'image_to_video' && (totalImages !== 1 || totalVideos > 0 || audioUrlCount > 0)) {
      return 'yobox image_to_video 需要且只能传 1 张参考图';
    }
    if (mode === 'first_last_frame' && (totalImages !== 2 || totalVideos > 0 || audioUrlCount > 0)) {
      return 'yobox first_last_frame 需要且只能传 2 张参考图';
    }
    if (mode === 'multi_ref' && totalRefs === 0) {
      return 'yobox multi_ref 至少需要一个参考素材';
    }
    if (mode === 'text_to_video' && totalRefs > 0) {
      return 'yobox text_to_video 不能携带参考素材';
    }
  }
  return '';
}

function isSupportedVideo(file) {
  if (allowedVideoTypes.has(file.type)) return true;
  const name = file.name.toLowerCase();
  return name.endsWith('.mp4') || name.endsWith('.mov');
}

function fileKey(file) {
  return `${file.name}|${file.size}|${file.lastModified}`;
}

function videoDurationFor(file) {
  const info = videoFileInfo.value.find((item) => item.key === fileKey(file));
  return info?.duration || 0;
}

async function updateVideoFileInfo(files) {
  const known = new Map(videoFileInfo.value.map((info) => [info.key, info]));
  const next = [];
  for (const file of files) {
    const key = fileKey(file);
    if (known.has(key)) {
      next.push(known.get(key));
    } else {
      next.push({ key, duration: await readVideoDuration(file) });
    }
  }
  videoFileInfo.value = next;
}

function readVideoDuration(file) {
  return new Promise((resolve) => {
    const video = document.createElement('video');
    const url = URL.createObjectURL(file);
    const finish = (duration) => {
      URL.revokeObjectURL(url);
      resolve(Number.isFinite(duration) ? duration : 0);
    };
    video.preload = 'metadata';
    video.onloadedmetadata = () => finish(video.duration);
    video.onerror = () => finish(0);
    video.src = url;
  });
}

function alignDurationWithReferenceVideos() {
  if (activeProvider.value?.type !== 'yobox' || videoFiles.value.length === 0) return;
  const requiredDuration = Math.max(5, referenceVideoDurationCeil.value);
  if (requiredDuration > 15) {
    showToast('yobox 参考视频总时长不能超过 15 秒');
    return;
  }
  if (form.duration < requiredDuration) {
    form.duration = requiredDuration;
    showToast(`已将 yobox 时长调整为 ${requiredDuration}s`);
  }
}
</script>
