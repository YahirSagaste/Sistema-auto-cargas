let isLoadingFiles = false;
let isProcessingCargas = false;
let isPreparingManualFiles = false;
let manualFiles = [];
let cargasHistoryLogs = [];
window.apiCatalogs = {};

function stripUiEmoji(value) {
  return String(value == null ? '' : value).replace(/[\u{1F000}-\u{1FAFF}\u{2600}-\u{27BF}\uFE0F\u200D]/gu, '');
}

function escapeHtml(value) {
  return stripUiEmoji(value).replace(/[&<>"']/g, character => ({
    '&': '&amp;',
    '<': '&lt;',
    '>': '&gt;',
    '"': '&quot;',
    "'": '&#39;'
  }[character]));
}

function updateCargasSelection() {
  const checkboxes = Array.from(document.querySelectorAll('#staging-table-body .cargas-file-checkbox'));
  const selectedCount = checkboxes.filter(checkbox => checkbox.checked).length;
  const visibleCheckboxes = checkboxes.filter(checkbox => {
    const row = checkbox.closest('tr');
    return row && row.style.display !== 'none';
  });
  const selectedVisibleCount = visibleCheckboxes.filter(checkbox => checkbox.checked).length;
  const button = document.getElementById('btnEjecutarLote');
  const help = document.getElementById('cargasSelectionHelp');
  const selectAll = document.getElementById('selectAllCargas');

  if (button) {
    button.disabled = selectedCount === 0 || isProcessingCargas;
    button.textContent = isProcessingCargas
      ? 'Carga en proceso...'
      : (selectedCount ? `Cargar seleccionados (${selectedCount})` : 'Cargar seleccionados');
  }
  if (help) {
    help.textContent = selectedCount
      ? `${selectedCount} archivo(s) seleccionados. Verifica campaña y CallingList antes de procesar.`
      : 'Selecciona campaña y CallingList de Genesys Engage para procesar.';
  }
  if (selectAll) {
    selectAll.disabled = visibleCheckboxes.length === 0 || isProcessingCargas;
    selectAll.checked = visibleCheckboxes.length > 0 && selectedVisibleCount === visibleCheckboxes.length;
    selectAll.indeterminate = selectedVisibleCount > 0 && selectedVisibleCount < visibleCheckboxes.length;
  }
}

function setCargasProcessingState(processing) {
  isProcessingCargas = processing;
  const dailyButton = document.getElementById('btnLoteDiario');
  if (dailyButton) {
    dailyButton.disabled = processing;
    dailyButton.textContent = processing ? 'Carga en proceso...' : 'Cargar mapeados de hoy';
  }
  document.querySelectorAll('.cargas-append-button').forEach(button => {
    button.disabled = processing;
  });
  document.querySelectorAll('.cargas-manual-picker').forEach(button => {
    button.disabled = processing || isPreparingManualFiles;
  });
  updateCargasSelection();
}

function filterDetectedFiles() {
  const search = document.getElementById('cargasFileSearch');
  const platformFilter = document.getElementById('cargasPlatformFilter');
  const mappingFilter = document.getElementById('cargasMappingFilter');
  const uploadStatusFilter = document.getElementById('cargasUploadStatusFilter');
  const query = search ? search.value.trim().toLocaleLowerCase() : '';
  const selectedPlatform = platformFilter ? platformFilter.value : '';
  const selectedMapping = mappingFilter ? mappingFilter.value : '';
  const selectedUploadStatus = uploadStatusFilter ? uploadStatusFilter.value : '';
  const tbody = document.getElementById('staging-table-body');
  if (!tbody) return;

  const rows = Array.from(tbody.querySelectorAll('.cargas-file-row'));
  let visibleRows = 0;
  rows.forEach(row => {
    const filename = row.dataset.filename || '';
    const index = row.id.replace('row-file-', '');
    const platform = getNormalizedPlatform(getRowPlatform(index));
    const status = row.querySelector('.cargas-mapping-status');
    const mapped = Boolean(status && status.classList.contains('is-mapped'));
    const uploadStatus = row.dataset.uploadStatus || 'unknown';
    const searchable = filename.toLocaleLowerCase();
    const matchesSearch = !query || searchable.includes(query);
    const matchesPlatform = !selectedPlatform || platform === selectedPlatform;
    const matchesMapping = !selectedMapping || (selectedMapping === 'mapped' ? mapped : !mapped);
    const matchesUploadStatus = !selectedUploadStatus || uploadStatus === selectedUploadStatus;
    const visible = matchesSearch && matchesPlatform && matchesMapping && matchesUploadStatus;

    row.style.display = visible ? '' : 'none';
    if (visible) visibleRows++;
  });

  const previousEmptyRow = tbody.querySelector('.cargas-filter-empty-row');
  if (previousEmptyRow) previousEmptyRow.remove();
  if (rows.length > 0 && visibleRows === 0) {
    const emptyRow = document.createElement('tr');
    emptyRow.className = 'cargas-empty-row cargas-filter-empty-row';
    emptyRow.innerHTML = '<td colspan="5">No hay archivos que coincidan con los filtros.</td>';
    tbody.appendChild(emptyRow);
  }
  updateCargasSelection();
}

function clearDetectedFileFilters() {
  const search = document.getElementById('cargasFileSearch');
  const platform = document.getElementById('cargasPlatformFilter');
  const mapping = document.getElementById('cargasMappingFilter');
  const uploadStatus = document.getElementById('cargasUploadStatusFilter');
  if (search) search.value = '';
  if (platform) platform.value = '';
  if (mapping) mapping.value = '';
  if (uploadStatus) uploadStatus.value = '';
  filterDetectedFiles();
}

function setDetectedFileUploadStatus(fileName, uploaded) {
  const fileKey = String(fileName || '').toLocaleLowerCase();
  const rows = document.querySelectorAll('#staging-table-body .cargas-file-row');
  rows.forEach(row => {
    if (String(row.dataset.filename || '').toLocaleLowerCase() !== fileKey) return;
    row.dataset.uploadStatus = uploaded ? 'loaded' : 'unloaded';
    const badge = row.querySelector('.cargas-upload-status');
    if (badge) {
      badge.className = `cargas-upload-status ${uploaded ? 'is-loaded' : 'is-unloaded'}`;
      badge.textContent = uploaded ? 'Cargado' : 'Sin Cargar';
    }
  });
  filterDetectedFiles();
}

function logToCargasConsole(message, type = 'info') {
  const logDiv = document.getElementById('cargasLog');
  if (!logDiv) return;

  const entry = document.createElement('div');
  entry.className = `cargas-log-entry ${type}`;
  entry.textContent = `[${new Date().toLocaleTimeString()}] ${stripUiEmoji(message)}`;
  logDiv.appendChild(entry);
  logDiv.scrollTop = logDiv.scrollHeight;
}

function cargasLimpiarLog() {
    const logDiv = document.getElementById('cargasLog');
    if (logDiv) logDiv.innerHTML = '';
}

function getCargasLogStatus(log) {
  const type = String(log.tipo_log || '').toLocaleLowerCase();
  const message = String(log.mensaje || '').toLocaleLowerCase();
  if (type === 'error' || Number(log.registros_error || 0) > 0) return 'error';
  if (
    type === 'warn' ||
    type === 'warning' ||
    message.includes('eliminad') ||
    message.includes('borrad') ||
    message.includes('alerta')
  ) return 'warn';
  return 'success';
}

function getCargasLogPlatform(log) {
  const rawPlatform = String(log.plataforma || 'SISTEMA').trim().toLocaleUpperCase();
  if (rawPlatform.includes('GO') && rawPlatform.includes('CONTACT')) return 'GOCONTACT';
  if (rawPlatform.includes('CLOUD')) return 'GENESYS CLOUD';
  if (rawPlatform.includes('ENGAGE')) return 'ENGAGE';
  return 'SISTEMA';
}

function filterCargasHistory() {
  const search = document.getElementById('cargasLogSearch');
  const statusFilter = document.getElementById('cargasLogStatusFilter');
  const platformFilter = document.getElementById('cargasLogPlatformFilter');
  const query = search ? search.value.trim().toLocaleLowerCase() : '';
  const status = statusFilter ? statusFilter.value : '';
  const platform = platformFilter ? platformFilter.value : '';
  const filteredLogs = cargasHistoryLogs.filter(log => {
    const searchable = [
      log.nombre_archivo,
      log.campana,
      log.calling_list,
      log.mensaje,
      log.plataforma,
    ].join(' ').toLocaleLowerCase();
    return (!query || searchable.includes(query)) &&
      (!status || getCargasLogStatus(log) === status) &&
      (!platform || getCargasLogPlatform(log) === platform);
  });

  const count = { success: 0, warn: 0, error: 0 };
  filteredLogs.forEach(log => count[getCargasLogStatus(log)]++);
  const summaryValues = {
    cargasLogCount: filteredLogs.length,
    cargasLogSuccessCount: count.success,
    cargasLogWarningCount: count.warn,
    cargasLogErrorCount: count.error,
  };
  Object.keys(summaryValues).forEach(id => {
    const element = document.getElementById(id);
    if (element) element.textContent = String(summaryValues[id]);
  });

  const tbody = document.getElementById('cargasHistoryTableBody');
  if (!tbody) return;
  if (filteredLogs.length === 0) {
    const hasLogs = cargasHistoryLogs.length > 0;
    tbody.innerHTML = `<tr class="cargas-history-empty"><td colspan="7">${
      hasLogs
        ? 'No hay registros que coincidan con los filtros.'
        : 'No hay eventos registrados para esta fecha.'
    }</td></tr>`;
    return;
  }

  tbody.innerHTML = filteredLogs.map(log => {
    const result = getCargasLogStatus(log);
    const statusLabels = { success: 'Correcto', warn: 'Aviso', error: 'Error' };
    const platform = getCargasLogPlatform(log);
    const total = Number(log.registros_totales || 0);
    const processed = Number(log.registros_procesados || 0);
    const errors = Number(log.registros_error || 0);
    const campaign = log.campana || 'N/A';
    const callingList = log.calling_list || 'N/A';
    const message = log.mensaje || 'Sin mensaje adicional.';
    return `
      <tr class="cargas-history-row is-${result}">
        <td class="cargas-history-time">${escapeHtml(obtenerHoraLog(log))}</td>
        <td><span class="cargas-history-status is-${result}">${statusLabels[result]}</span></td>
        <td class="cargas-history-file" title="${escapeHtml(log.nombre_archivo || 'N/A')}">${escapeHtml(log.nombre_archivo || 'N/A')}</td>
        <td><span class="cargas-history-platform is-${platform.toLocaleLowerCase().replace(/\s+/g, '-')}">${escapeHtml(platform)}</span></td>
        <td class="cargas-history-counts">
          <strong>${processed}</strong><span> / ${total}</span>
          ${errors ? `<small>${errors} error(es)</small>` : ''}
        </td>
        <td>${escapeHtml(log.tiempo_ejecucion || 'N/A')}</td>
        <td>
          <details class="cargas-history-details">
            <summary>Ver detalle</summary>
            <div class="cargas-history-detail-content">
              <span><b>Campaña:</b> ${escapeHtml(campaign)}</span>
              <span><b>CallingList:</b> ${escapeHtml(callingList)}</span>
              <p>${escapeHtml(message)}</p>
            </div>
          </details>
        </td>
      </tr>`;
  }).join('');
}

function getNormalizedPlatform(rawPlatform) {
  if (!rawPlatform) return 'ENGAGE';
  const str = rawPlatform.toString().toUpperCase().replace(/[\s\-_]+/g, '');
  if (str.includes('GOCONTACT') || str.includes('CONTACT')) {
    return 'GOCONTACT';
  }
  if (str.includes('CLOUD') || str === 'GENESYS') {
    return 'GENESYS_CLOUD';
  }
  if (str.includes('ENGAGE')) {
    return 'ENGAGE';
  }
  return 'ENGAGE';
}

function getRowPlatform(index) {
  const platformSelect = document.getElementById(`select-platform-${index}`);
  return platformSelect ? platformSelect.value : 'ENGAGE';
}

function getBttcCallingListTarget(fileName) {
  let stem = String(fileName || '').replace(/\.csv$/i, '').replace(/^\d{8}_/, '');
  stem = stem.replace(/_\d+$/, '');
  if (!/_BTTC$/i.test(stem)) return '';
  if (/_[A-Z]_BTTC$/i.test(stem)) {
    return stem.replace(/_[A-Z]_BTTC$/i, '_BTC');
  }
  return stem.replace(/_BTTC$/i, '_BTC');
}

function getCallingListNameCandidates(fileName) {
  let stem = String(fileName || '').split(/[\\/]/).pop().replace(/\.csv$/i, '');
  stem = stem.replace(/^\d{8}_/, '');

  const candidates = [];
  const addCandidate = value => {
    if (value && !candidates.some(candidate => candidate.toLocaleLowerCase() === value.toLocaleLowerCase())) {
      candidates.push(value);
    }
  };

  addCandidate(stem);
  const withoutTrailingDate = stem.replace(/_\d{8}$/, '');
  addCandidate(withoutTrailingDate);
  addCandidate(stem.replace(/_\d+$/, ''));
  addCandidate(withoutTrailingDate.replace(/_\d+$/, ''));

  return candidates;
}

function readManualFileAsBase64(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => {
      const dataUrl = String(reader.result || '');
      const separator = dataUrl.indexOf(',');
      if (separator < 0) {
        reject(new Error(`No se pudo leer '${file.name}'.`));
        return;
      }
      resolve(dataUrl.slice(separator + 1));
    };
    reader.onerror = () => reject(reader.error || new Error(`No se pudo leer '${file.name}'.`));
    reader.readAsDataURL(file);
  });
}

async function handleManualFileSelection(input) {
  const selectedFiles = Array.from(input.files || []);
  if (selectedFiles.length === 0) return;
  if (isLoadingFiles || isProcessingCargas || isPreparingManualFiles) {
    showCustomToast('Espera a que termine el proceso actual antes de seleccionar archivos.', 'error');
    input.value = '';
    return;
  }

  const acceptedFiles = selectedFiles.filter(file => /\.(csv|zip)$/i.test(file.name));
  const ignoredFiles = selectedFiles
    .filter(file => !/\.(csv|zip)$/i.test(file.name))
    .map(file => `${file.name} (extensión no compatible)`);
  if (acceptedFiles.length === 0) {
    const details = ignoredFiles.slice(0, 5).join('; ');
    logToCargasConsole(
      `No hay archivos CSV o ZIP compatibles.${details ? ` Archivos seleccionados: ${details}` : ''}`,
      'error'
    );
    showCustomToast('No se encontraron archivos CSV o ZIP compatibles. Revisa la bitácora.', 'error');
    input.value = '';
    return;
  }

  isPreparingManualFiles = true;
  document.querySelectorAll('.cargas-manual-picker').forEach(button => {
    button.disabled = true;
  });
  const refreshButton = document.getElementById('btnActualizarCargas');
  if (refreshButton) refreshButton.disabled = true;
  try {
    logToCargasConsole(`Preparando ${acceptedFiles.length} archivo(s) seleccionados...`, 'info');
    const uploadFiles = [];
    for (const file of acceptedFiles) {
      uploadFiles.push({
        file_name: file.name,
        content_base64: await readManualFileAsBase64(file)
      });
    }

    const result = await eel.cargas_prepare_manual_files(uploadFiles)();
    if (!result || !result.success) {
      throw new Error(result && result.error ? result.error : 'No se pudieron preparar los archivos seleccionados.');
    }

    const preparedItems = result.items || [];
    const manualFilesByName = new Map(
      manualFiles.map(item => [String(item.file_name || '').toLocaleLowerCase(), item])
    );
    preparedItems.forEach(item => {
      manualFilesByName.set(String(item.file_name || '').toLocaleLowerCase(), item);
    });
    manualFiles = Array.from(manualFilesByName.values());

    const totalIgnored = ignoredFiles.length + (result.ignored_count || 0);
    logToCargasConsole(
      `Se agregaron ${preparedItems.length} lista(s) manuales${totalIgnored ? `; se omitieron ${totalIgnored} elemento(s)` : ''}.`,
      totalIgnored ? 'warn' : 'success'
    );
    [...ignoredFiles, ...(result.ignored_files || [])]
      .slice(0, 10)
      .forEach(detail => logToCargasConsole(`Archivo omitido: ${detail}`, 'warn'));
    if (totalIgnored > 10) {
      logToCargasConsole(`Se omitieron ${totalIgnored - 10} elemento(s) más.`, 'warn');
    }
    await loadDetectedFiles();
  } catch (error) {
    const detail = error && error.message ? error.message : String(error);
    logToCargasConsole(`Error al preparar la selección manual: ${detail}`, 'error');
    showCustomToast('No se pudieron preparar los archivos. Revisa la bitácora.', 'error');
  } finally {
    isPreparingManualFiles = false;
    document.querySelectorAll('.cargas-manual-picker').forEach(button => {
      button.disabled = isProcessingCargas;
    });
    if (refreshButton) refreshButton.disabled = isProcessingCargas;
    input.value = '';
  }
}

async function loadDetectedFiles() {
  if (isLoadingFiles) return;
  isLoadingFiles = true;

  logToCargasConsole("Consultando archivos de Descargas y selecciones manuales...", "info");

  const tbody = document.getElementById('staging-table-body');
  if (!tbody) {
    isLoadingFiles = false;
    return;
  }

  tbody.innerHTML = '<tr class="cargas-empty-row"><td colspan="5">Consultando archivos disponibles...</td></tr>';

  try {
    const detectedFiles = await eel.cargas_get_detected_files_summary()();
    let rawFiles = [...manualFiles, ...(detectedFiles || [])];
    logToCargasConsole(`Consulta completa. Archivos detectados: ${rawFiles ? rawFiles.length : 0}.`, "success");
    const sourceStatus = document.getElementById('cargasEstado');
    if (sourceStatus) {
      sourceStatus.textContent = manualFiles.length
        ? `Origen: Descargas + ${manualFiles.length} manual(es)`
        : 'Origen: Descargas';
    }
    
    if (typeof updateDashboardCounters === 'function') {
      updateDashboardCounters(rawFiles);
    }

    tbody.innerHTML = '';

    if (!rawFiles || rawFiles.length === 0) {
      tbody.innerHTML = '<tr class="cargas-empty-row"><td colspan="5">No se encontraron archivos en Descargas ni selecciones manuales.</td></tr>';
      updateCargasSelection();
      isLoadingFiles = false;
      return;
    }

    // Filtrar duplicados
    const uniqueMap = new Map();
    rawFiles.forEach(item => {
      const fileKey = String(item.file_name || '').toLocaleLowerCase();
      if (!uniqueMap.has(fileKey)) {
        uniqueMap.set(fileKey, item);
      }
    });

    const files = Array.from(uniqueMap.values());

    files.sort((a, b) => String(a.file_name || '').localeCompare(
      String(b.file_name || ''),
      undefined,
      { numeric: true, sensitivity: 'base' }
    ));

    let uploadStatuses = {};
    let uploadStatusLookupSucceeded = false;
    try {
      const statusResult = await eel.cargas_get_uploaded_file_statuses(
        files.map(item => item.file_name)
      )();
      if (statusResult && statusResult.success && statusResult.statuses) {
        uploadStatuses = statusResult.statuses;
        uploadStatusLookupSucceeded = true;
      } else {
        logToCargasConsole(
          `No se pudo consultar la bitácora para el estado de carga: ${statusResult && statusResult.error ? statusResult.error : 'error desconocido'}.`,
          "error"
        );
      }
    } catch (error) {
      logToCargasConsole(`No se pudo consultar la bitácora para el estado de carga: ${error}.`, "error");
    }

    let rawENGAGE = {};
    try {
      rawENGAGE = await eel.cargas_get_api_full_catalog('MEX', 'ENGAGE')();
    } catch (err) {
      console.warn("Error al cargar el catálogo de Genesys Engage:", err);
    }

    const createDatalist = (id, items) => {
      let dl = document.getElementById(id);
      if (!dl) {
        dl = document.createElement('datalist');
        dl.id = id;
        document.body.appendChild(dl);
      }
      dl.innerHTML = items.map(cmp => `<option value="${escapeHtml(cmp)}"></option>`).join('');
    };

    createDatalist('dl-campaigns-ENGAGE', Object.keys(rawENGAGE || {}));

    files.forEach((item, globalIndex) => {
      const defaultCampaign = item.campaign ? item.campaign : '';
      const defaultCallingList = item.calling_list ? item.calling_list : '';
      const isMissingToday = item.exists_today === false;

      const platformKey = 'ENGAGE';
      const isMapped = Boolean(item.campaign && item.calling_list);
      const callingListAriaLabel = `CallingList de ${item.file_name}`;

      const campaignInputHtml = `
        <input
          type="text"
          class="cargas-input"
          id="input-cmp-${globalIndex}"
          list="dl-campaigns-${platformKey}"
          placeholder="Buscar campaña"
          aria-label="Campaña de ${escapeHtml(item.file_name)}"
          value="${escapeHtml(defaultCampaign)}"
          onchange="onCampaignSelected('${item.country || 'MEX'}', ${globalIndex})"
          autocomplete="off"
        />`;

      const callingListSelectHtml = `
        <select
          class="cargas-select"
          id="select-cl-${globalIndex}"
          aria-label="${escapeHtml(callingListAriaLabel)}"
          onfocus="onCallingListClick('${item.country || 'MEX'}', ${globalIndex})"
          onclick="onCallingListClick('${item.country || 'MEX'}', ${globalIndex})"
        >
          <option value="">Selecciona una lista</option>
        </select>`;

      const tr = document.createElement('tr');
      tr.id = `row-file-${globalIndex}`;
      tr.className = 'cargas-file-row';
      tr.dataset.filename = item.file_name;
      tr.dataset.sourceFilename = item.source_file_name || item.file_name;
      tr.dataset.manualFilePath = item.manual_file_path || '';
      const client = String(item.client || 'OTRO').toUpperCase();
      const clientClass = client === 'BANCO'
        ? 'is-banco'
        : client === 'COPPEL'
          ? 'is-coppel'
          : 'is-other';
      const manualBadge = item.manual
        ? '<span class="cargas-source-badge">Manual</span>'
        : '';
      tr.dataset.client = client;

      const mappingBadge = isMapped
        ? '<span class="cargas-mapping-status is-mapped">Mapeo listo</span>'
        : '<span class="cargas-mapping-status is-pending">Pendiente</span>';
      const uploadStatusValue = Object.prototype.hasOwnProperty.call(
        uploadStatuses,
        String(item.file_name || '').toLocaleLowerCase()
      )
        ? (uploadStatuses[String(item.file_name || '').toLocaleLowerCase()] ? 'loaded' : 'unloaded')
        : (uploadStatusLookupSucceeded ? 'unloaded' : 'unknown');
      tr.dataset.uploadStatus = uploadStatusValue;
      const uploadStatusBadge = uploadStatusValue === 'loaded'
        ? '<span class="cargas-upload-status is-loaded">Cargado</span>'
        : uploadStatusValue === 'unloaded'
          ? '<span class="cargas-upload-status is-unloaded">Sin Cargar</span>'
          : '<span class="cargas-upload-status is-unknown">Estado no disponible</span>';
      const missingBadge = isMissingToday
        ? '<span class="cargas-missing-status">No generado hoy</span>'
        : '';

      tr.innerHTML = `
        <td class="cargas-select-column">
          <input
            type="checkbox" 
            id="check-file-${globalIndex}" 
            class="cargas-file-checkbox"
            aria-label="Seleccionar ${escapeHtml(item.file_name)}"
          />
        </td>
        <td>
          <span class="cargas-file-name" title="${escapeHtml(item.file_name)}">${escapeHtml(item.file_name)}</span>
          <div class="cargas-file-meta">
            <select class="cargas-platform-select" id="select-platform-${globalIndex}" aria-label="Plataforma de ${escapeHtml(item.file_name)}" disabled>
              <option value="ENGAGE">Genesys Engage</option>
            </select>
            <span class="cargas-client-badge ${clientClass}">${escapeHtml(client)}</span>
            ${manualBadge}
            <span>${escapeHtml(item.country || 'MEX')}</span>${mappingBadge}${uploadStatusBadge}${missingBadge}
          </div>
        </td>
        <td>${campaignInputHtml}</td>
        <td>${callingListSelectHtml}</td>
        <td class="cargas-actions-column">
          <div class="cargas-row-actions">
            <button class="btn cargas-append-button" title="Cargar sin borrar registros previos" aria-label="Cargar ${escapeHtml(item.file_name)} sin borrar registros previos" onclick="processSelectedFiles('false', ${globalIndex})">Cargar sin borrar</button>
            <button class="btn" title="Guardar mapeo" onclick="saveSingleListMapping(this.closest('tr').dataset.filename, ${globalIndex})">Guardar</button>
            <button class="btn" title="Eliminar mapeo" onclick="deleteSingleMapping(this.closest('tr').dataset.filename, ${globalIndex})">Eliminar</button>
          </div>
        </td>
      `;
      tbody.appendChild(tr);
      tr.querySelector('.cargas-file-checkbox').dataset.filename = item.file_name;
      tr.querySelector('.cargas-file-checkbox').dataset.sourceFilename = item.source_file_name || item.file_name;
      tr.querySelector('.cargas-file-checkbox').dataset.manualFilePath = item.manual_file_path || '';
      document.getElementById(`select-platform-${globalIndex}`).value = platformKey;

      const selectCl = document.getElementById(`select-cl-${globalIndex}`);
      if (defaultCampaign && defaultCallingList && selectCl) {
          const option = document.createElement('option');
          option.value = stripUiEmoji(defaultCallingList);
          option.textContent = stripUiEmoji(defaultCallingList);
          option.selected = true;
          selectCl.appendChild(option);
          selectCl.dataset.loadedCampaign = defaultCampaign;
      }
    });
    filterDetectedFiles();
  } catch (error) {
    logToCargasConsole(`Error al cargar archivos: ${error}`, "error");
    console.error("Error:", error);
  } finally {
    isLoadingFiles = false;
  }
}

function onFilePlatformChanged(index) {
  const platform = getRowPlatform(index);
  const campaignInput = document.getElementById(`input-cmp-${index}`);
  const selectCl = document.getElementById(`select-cl-${index}`);
  const row = document.getElementById(`row-file-${index}`);

  if (!campaignInput || !selectCl) return;

  const fileName = row ? row.dataset.filename : '';
  campaignInput.value = '';
  campaignInput.setAttribute('list', `dl-campaigns-${platform}`);
  selectCl.disabled = platform === 'GOCONTACT';
  selectCl.setAttribute('aria-label', platform === 'GOCONTACT'
    ? `Destino automático de ${fileName}`
    : `Lista de contactos de ${fileName}`);
  selectCl.innerHTML = platform === 'GOCONTACT'
    ? '<option value="">La base activa se asignará automáticamente</option>'
    : '<option value="">Selecciona una lista</option>';
  delete selectCl.dataset.loadedCampaign;
  delete selectCl.dataset.destinationState;
  delete selectCl.dataset.destinationDatabase;

  const mappingStatus = row ? row.querySelector('.cargas-mapping-status') : null;
  if (mappingStatus) {
    mappingStatus.className = 'cargas-mapping-status is-pending';
    mappingStatus.textContent = 'Pendiente';
  }
  filterDetectedFiles();
  logToCargasConsole(platform === 'GOCONTACT'
    ? 'Plataforma GoContact seleccionada. Elige la campaña; la base activa se resolverá automáticamente.'
    : `Plataforma seleccionada: ${platform}. Vuelve a elegir la campaña y la lista.`, 'info');
}

async function onCampaignSelected(country, index) {
  const platform = getRowPlatform(index);
  const inputCmp = document.getElementById(`input-cmp-${index}`);
  const selectCl = document.getElementById(`select-cl-${index}`);

  if (!inputCmp || !selectCl) return;
  const campaignVal = inputCmp.value.trim();
  const row = document.getElementById(`row-file-${index}`);
  const mappingStatus = row ? row.querySelector('.cargas-mapping-status') : null;

  selectCl.innerHTML = platform === 'GOCONTACT'
    ? '<option value="">Consultando base activa de la campaña...</option>'
    : '<option value="">-- Seleccionar Calling List --</option>';
  delete selectCl.dataset.loadedCampaign;
  delete selectCl.dataset.destinationState;
  delete selectCl.dataset.destinationDatabase;
  if (mappingStatus) {
    mappingStatus.className = 'cargas-mapping-status is-pending';
    mappingStatus.textContent = 'Pendiente';
  }
  filterDetectedFiles();

  if (!campaignVal) return;

  await fetchCallingListsForCampaign(campaignVal, index, '', platform);
}

async function onCallingListClick(country, index) {
  const platform = getRowPlatform(index);
  const inputCmp = document.getElementById(`input-cmp-${index}`);
  const selectCl = document.getElementById(`select-cl-${index}`);

  if (!inputCmp || !selectCl) return;
  const campaignVal = inputCmp.value.trim();

  if (!campaignVal) {
    selectCl.innerHTML = '<option value="">Primero selecciona una campaña</option>';
    return;
  }

  if (selectCl.options.length > 1 && selectCl.dataset.loadedCampaign === campaignVal) {
    return;
  }

  await fetchCallingListsForCampaign(campaignVal, index, '', platform);
}

async function fetchCallingListsForCampaign(campaignVal, index, preselectCallingList = '', platform = 'ENGAGE') {
  const selectCl = document.getElementById(`select-cl-${index}`);
  if (!selectCl) return;
  const isGoContact = getNormalizedPlatform(platform) === 'GOCONTACT';

  selectCl.disabled = isGoContact;
  selectCl.innerHTML = '<option value="">Cargando listas...</option>';
  delete selectCl.dataset.destinationState;
  delete selectCl.dataset.destinationDatabase;
  delete selectCl.dataset.requiredCallingList;
  delete selectCl.dataset.requiredCallingListMissing;
  delete selectCl.dataset.bttcResolvedCampaign;

  try {
    logToCargasConsole(`Buscando listas para '${campaignVal}' en ${platform}...`, "info");
    
    const responseLists = await eel.cargas_get_calling_lists_by_campaign(campaignVal, platform)();
    const lists = Array.isArray(responseLists) ? responseLists : [];
    if (!isGoContact) {
      selectCl.dataset.bttcResolvedCampaign = campaignVal;
    }

    if (isGoContact) {
      selectCl.innerHTML = '';
      const option = document.createElement('option');
      option.value = '';

      if (lists.length === 1) {
        option.textContent = `Base automática: ${lists[0]}`;
        selectCl.dataset.destinationState = 'ready';
        selectCl.dataset.destinationDatabase = lists[0];
        logToCargasConsole(`Se usará automáticamente la única base activa de '${campaignVal}'.`, "success");
      } else if (lists.length > 1) {
        option.textContent = 'Varias bases activas: carga bloqueada';
        selectCl.dataset.destinationState = 'ambiguous';
        logToCargasConsole(`GoContact tiene ${lists.length} bases activas para '${campaignVal}'; la carga requiere una sola.`, "warn");
      } else {
        option.textContent = 'No hay una base activa disponible';
        selectCl.dataset.destinationState = 'missing';
        logToCargasConsole(`No hay una base activa disponible para '${campaignVal}' en GoContact.`, "warn");
      }

      selectCl.appendChild(option);
      selectCl.dataset.loadedCampaign = campaignVal;
      return;
    }

    selectCl.disabled = false;
    selectCl.innerHTML = '<option value="">Selecciona una lista</option>';

    if (Array.isArray(lists) && lists.length > 0) {
      lists.forEach(cl => {
        const opt = document.createElement('option');
        opt.value = stripUiEmoji(cl);
        opt.textContent = stripUiEmoji(cl);
        if (preselectCallingList && cl === preselectCallingList) {
          opt.selected = true;
        }
        selectCl.appendChild(opt);
      });
      if (lists.length === 1 && !preselectCallingList) {
        selectCl.value = stripUiEmoji(lists[0]);
      }
      selectCl.dataset.loadedCampaign = campaignVal;
      const row = document.getElementById(`row-file-${index}`);
      const expectedBttcList = getBttcCallingListTarget(row ? row.dataset.filename : '');
      if (expectedBttcList) {
        const matchingOption = Array.from(selectCl.options).find(option =>
          option.value.toLocaleLowerCase() === expectedBttcList.toLocaleLowerCase()
        );
        const mappedOption = preselectCallingList
          ? Array.from(selectCl.options).find(option =>
              option.value.toLocaleLowerCase() === preselectCallingList.toLocaleLowerCase()
            )
          : null;
        if (mappedOption) {
          selectCl.value = mappedOption.value;
          logToCargasConsole(
            `Se priorizó el mapeo guardado '${mappedOption.value}' para BTTC.`,
            "success"
          );
        } else if (matchingOption) {
          selectCl.value = matchingOption.value;
          selectCl.dataset.requiredCallingList = matchingOption.value;
          logToCargasConsole(
            `BTTC se cargará en la CallingList '${matchingOption.value}'.`,
            "success"
          );
        } else {
          delete selectCl.dataset.requiredCallingList;
          logToCargasConsole(
            `No se encontró la CallingList preferida '${expectedBttcList}' para BTTC; puedes seleccionar otra.`,
            "warn"
          );
        }
      } else {
        if (!selectCl.value) {
          const candidates = getCallingListNameCandidates(
            row ? row.dataset.filename : ''
          );
          const matchingOption = Array.from(selectCl.options).find(option =>
            candidates.some(candidate =>
              option.value.toLocaleLowerCase() === candidate.toLocaleLowerCase()
            )
          );
          if (matchingOption) {
            selectCl.value = matchingOption.value;
            logToCargasConsole(
              `CallingList '${matchingOption.value}' seleccionada automáticamente por el nombre del archivo.`,
              "success"
            );
          } else {
            logToCargasConsole(`${lists.length} lista(s) encontradas en ${platform}.`, "success");
          }
        } else {
          logToCargasConsole(`${lists.length} lista(s) encontradas en ${platform}.`, "success");
        }
      }
    } else {
      const row = document.getElementById(`row-file-${index}`);
      const expectedBttcList = getBttcCallingListTarget(row ? row.dataset.filename : '');
      selectCl.innerHTML = expectedBttcList
        ? `<option value="">No se encontró ${escapeHtml(expectedBttcList)}; selecciona otra lista</option>`
        : '<option value="">No hay listas para esta campaña</option>';
      logToCargasConsole(expectedBttcList
        ? `No se encontró la CallingList preferida '${expectedBttcList}' para BTTC.`
        : `No se encontraron listas en ${platform}.`, "warn");
    }
  } catch (err) {
    console.error(err);
    selectCl.disabled = isGoContact;
    selectCl.innerHTML = `<option value="">${isGoContact ? 'Error al consultar las bases activas' : 'Error al cargar listas'}</option>`;
    if (isGoContact) {
      selectCl.dataset.destinationState = 'error';
      delete selectCl.dataset.loadedCampaign;
    }
    const row = document.getElementById(`row-file-${index}`);
    const expectedBttcList = getBttcCallingListTarget(row ? row.dataset.filename : '');
    if (expectedBttcList) {
      selectCl.disabled = false;
      selectCl.dataset.bttcResolvedCampaign = campaignVal;
    }
    logToCargasConsole(`Error en la API de ${platform}.`, "error");
  }
}

async function ensureBttcCallingList(campaign, index) {
  const selectCl = document.getElementById(`select-cl-${index}`);
  const row = document.getElementById(`row-file-${index}`);
  const expectedCallingList = getBttcCallingListTarget(row ? row.dataset.filename : '');
  if (!expectedCallingList || !selectCl) return true;

  if (
    selectCl.dataset.loadedCampaign !== campaign ||
    selectCl.dataset.bttcResolvedCampaign !== campaign
  ) {
    await fetchCallingListsForCampaign(campaign, index, selectCl.value, 'ENGAGE');
  }

  return true;
}

async function ensureGocontactDestination(campaign, index) {
  const selectCl = document.getElementById(`select-cl-${index}`);
  if (!selectCl) return false;

  if (selectCl.dataset.loadedCampaign !== campaign) {
    await fetchCallingListsForCampaign(campaign, index, '', 'GOCONTACT');
  }

  if (selectCl.dataset.destinationState === 'ready') return true;

  const message = selectCl.dataset.destinationState === 'ambiguous'
    ? 'GoContact encontró varias bases activas para esta campaña; la carga se detuvo.'
    : 'GoContact no encontró exactamente una base activa disponible para esta campaña.';
  showCustomToast(message, 'error');
  return false;
}

function showCustomToast(message, type = 'success') {
  let toastContainer = document.getElementById('toast-container');
  if (!toastContainer) {
    toastContainer = document.createElement('div');
    toastContainer.id = 'toast-container';
    toastContainer.style.cssText = `
      position: fixed;
      top: 20px;
      right: 20px;
      z-index: 99999;
      display: flex;
      flex-direction: column;
      gap: 10px;
    `;
    document.body.appendChild(toastContainer);
  }

  const isSuccess = type === 'success';
  const bgColor = isSuccess ? '#065f46' : '#991b1b';
  const borderColor = isSuccess ? '#10b981' : '#f87171';
  const toast = document.createElement('div');
  toast.style.cssText = `
    background: ${bgColor};
    color: #ffffff;
    border-left: 4px solid ${borderColor};
    padding: 12px 18px;
    border-radius: 8px;
    box-shadow: 0 10px 15px -3px rgba(0, 0, 0, 0.4);
    display: flex;
    align-items: center;
    gap: 12px;
    font-size: 0.9rem;
    font-weight: 500;
    min-width: 300px;
    opacity: 0;
    transform: translateY(-10px);
    transition: all 0.3s ease;
  `;

  toast.innerHTML = `
    <span class="cargas-toast-indicator" style="color: ${borderColor};"></span>
    <span>${escapeHtml(message)}</span>
  `;

  toastContainer.appendChild(toast);

  setTimeout(() => {
    toast.style.opacity = '1';
    toast.style.transform = 'translateY(0)';
  }, 10);

  setTimeout(() => {
    toast.style.opacity = '0';
    toast.style.transform = 'translateY(-10px)';
    setTimeout(() => toast.remove(), 300);
  }, 3500);
}

function showConfirmModal(message, onConfirm) {
  let modalOverlay = document.getElementById('custom-confirm-modal');
  if (modalOverlay) modalOverlay.remove();

  modalOverlay = document.createElement('div');
  modalOverlay.id = 'custom-confirm-modal';
  modalOverlay.style.cssText = `
    position: fixed;
    top: 0; left: 0; right: 0; bottom: 0;
    background: rgba(0, 0, 0, 0.7);
    backdrop-filter: blur(4px);
    display: flex;
    align-items: center;
    justify-content: center;
    z-index: 100000;
  `;

  modalOverlay.innerHTML = `
    <div style="
      background: #1e293b;
      border: 1px solid var(--borde, #334155);
      border-radius: 12px;
      padding: 24px;
      width: 400px;
      max-width: 90%;
      box-shadow: 0 20px 25px -5px rgba(0,0,0,0.5);
      text-align: center;
      color: #ffffff;
    ">
      <h3 style="margin: 0 0 10px 0; font-size: 1.1rem; color: #f87171;">¿Eliminar mapeo?</h3>
      <p style="font-size: 0.9rem; color: #94a3b8; margin-bottom: 24px;">${escapeHtml(message)}</p>
      <div style="display: flex; gap: 12px; justify-content: center;">
        <button id="modal-cancel-btn" class="btn" style="background: #475569; color: #fff; padding: 8px 16px; border-radius: 6px; cursor: pointer;">Cancelar</button>
        <button id="modal-confirm-btn" class="btn rojo" style="background: #ef4444; color: #fff; padding: 8px 16px; border-radius: 6px; cursor: pointer; font-weight: bold;">Sí, eliminar</button>
      </div>
    </div>
  `;

  document.body.appendChild(modalOverlay);

  document.getElementById('modal-cancel-btn').onclick = () => modalOverlay.remove();
  document.getElementById('modal-confirm-btn').onclick = () => {
    modalOverlay.remove();
    onConfirm();
  };
}

async function saveSingleListMapping(fileName, index) {
  const campaignInput = document.getElementById(`input-cmp-${index}`);
  const callingListSelect = document.getElementById(`select-cl-${index}`);
  const row = document.getElementById(`row-file-${index}`);
  const platform = getRowPlatform(index);
  const isGoContact = platform === 'GOCONTACT';

  const campaign = campaignInput ? campaignInput.value.trim() : '';
  if (campaign && !(await ensureBttcCallingList(campaign, index))) return;
  const callingList = isGoContact ? '' : (callingListSelect ? callingListSelect.value.trim() : '');

  if (!campaign || (!isGoContact && !callingList)) {
    showCustomToast(isGoContact
      ? "Debes seleccionar una campaña antes de guardar."
      : "Debes seleccionar una Campaña y una Calling List antes de guardar.", "error");
    return;
  }

  if (isGoContact && !(await ensureGocontactDestination(campaign, index))) return;

  logToCargasConsole(`Guardando mapeo para '${fileName}' en ${platform}...`, "info");

  let result;
  try {
    result = await eel.cargas_save_mapping(fileName, campaign, callingList, 'MEX', platform)();
  } catch (error) {
    const detail = error && error.message ? error.message : String(error);
    logToCargasConsole(`Error al guardar el mapeo de '${fileName}': ${detail}`, 'error');
    showCustomToast("No se guardó el mapeo. Revisa el detalle en la bitácora.", "error");
    return;
  }

  if (result && result.success) {
    logToCargasConsole(`Mapeo guardado para '${fileName}' en ${platform}.`, "success");
    const mappingStatus = row ? row.querySelector('.cargas-mapping-status') : null;
    if (mappingStatus) {
      mappingStatus.className = 'cargas-mapping-status is-mapped';
      mappingStatus.textContent = 'Mapeo listo';
    }
    if (row && row.dataset.manualFilePath) {
      const manualFile = manualFiles.find(item => item.manual_file_path === row.dataset.manualFilePath);
      if (manualFile) {
        manualFile.campaign = campaign;
        manualFile.calling_list = callingList;
        manualFile.has_db_mapping = true;
      }
    }

    filterDetectedFiles();
    showCustomToast(`Mapeo guardado correctamente (${platform})`, "success");
  } else {
    const detail = result && result.error ? result.error : "El backend no devolvió detalles.";
    logToCargasConsole(`Error al guardar el mapeo de '${fileName}': ${detail}`, "error");
    showCustomToast("No se guardó el mapeo. Revisa el detalle en la bitácora.", "error");
  }
}

async function deleteSingleMapping(fileName, index) {
  const row = document.getElementById(`row-file-${index}`);
  const platform = getRowPlatform(index);

  showConfirmModal(`¿Deseas eliminar el mapeo guardado para '${fileName}'?`, async () => {
    const ok = await eel.cargas_delete_mapping(fileName, platform)();
    if (ok) {
      logToCargasConsole(`Mapeo eliminado para '${fileName}'.`, "warn");
      const mappingStatus = row ? row.querySelector('.cargas-mapping-status') : null;
      if (mappingStatus) {
        mappingStatus.className = 'cargas-mapping-status is-pending';
        mappingStatus.textContent = 'Pendiente';
      }
      if (row && row.dataset.manualFilePath) {
        const manualFile = manualFiles.find(item => item.manual_file_path === row.dataset.manualFilePath);
        if (manualFile) {
          manualFile.campaign = '';
          manualFile.calling_list = '';
          manualFile.has_db_mapping = false;
        }
      }
      filterDetectedFiles();

      const inputCmp = document.getElementById(`input-cmp-${index}`);
      const selectCl = document.getElementById(`select-cl-${index}`);
      if (inputCmp) inputCmp.value = '';
      if (selectCl) {
        selectCl.innerHTML = '<option value="">Selecciona una lista</option>';
        delete selectCl.dataset.loadedCampaign;
      }

      showCustomToast("Mapeo eliminado correctamente", "error");
    } else {
      showCustomToast("Error al eliminar el mapeo de PostgreSQL.", "error");
    }
  });
}

function toggleSelectAllCargas(masterCheckbox) {
  const checkboxes = Array.from(document.querySelectorAll('#staging-table-body .cargas-file-checkbox'))
    .filter(checkbox => {
      const row = checkbox.closest('tr');
      return row && row.style.display !== 'none';
    });
  checkboxes.forEach(checkbox => checkbox.checked = masterCheckbox.checked);
  updateCargasSelection();
}

async function processSelectedFiles(eliminarOverride = null, singleFileIndex = null) {
  if (isProcessingCargas) {
    showCustomToast("Ya hay una carga en curso. Espera a que termine.", "error");
    return;
  }

  const checkboxes = singleFileIndex === null
    ? document.querySelectorAll('#staging-table-body .cargas-file-checkbox:checked')
    : [document.getElementById(`check-file-${singleFileIndex}`)].filter(Boolean);

  if (checkboxes.length === 0) {
    showCustomToast("Debes seleccionar al menos un archivo para cargar.", "error");
    return;
  }

  setCargasProcessingState(true);
  try {
    const payload = [];
    let hasErrors = false;

    for (const cb of Array.from(checkboxes)) {
      const index = cb.id.replace('check-file-', '');
      const fileName = cb.dataset.filename;

      const inputCmp = document.getElementById(`input-cmp-${index}`);
      const selectCl = document.getElementById(`select-cl-${index}`);

      const campaign = inputCmp ? inputCmp.value.trim() : '';
      const platform = getRowPlatform(index);
      const isGoContact = platform === 'GOCONTACT';
      if (campaign && !(await ensureBttcCallingList(campaign, index))) {
        hasErrors = true;
        continue;
      }
      const callingList = isGoContact ? '' : (selectCl ? selectCl.value.trim() : '');

      if (!campaign || (!isGoContact && !callingList)) {
        showCustomToast(isGoContact
          ? `El archivo '${fileName}' no tiene Campaña asignada.`
          : `El archivo '${fileName}' no tiene Campaña o Calling List asignada.`, "error");
        hasErrors = true;
        continue;
      }

      if (isGoContact && !(await ensureGocontactDestination(campaign, index))) {
        hasErrors = true;
        continue;
      }

      const payloadItem = {
        file_name: fileName,
        source_file_name: cb.dataset.sourceFilename || fileName,
        campaign: campaign,
        calling_list: callingList,
        platform: platform
      };
      if (cb.dataset.manualFilePath) payloadItem.manual_file_path = cb.dataset.manualFilePath;
      if (eliminarOverride !== null) payloadItem.eliminar_override = eliminarOverride;
      payload.push(payloadItem);
    }

    if (hasErrors || payload.length === 0) return;

    payload.sort((a, b) => String(a.file_name || '').localeCompare(
      String(b.file_name || ''),
      undefined,
      { numeric: true, sensitivity: 'base' }
    ));
    const totalListas = payload.length;

    const appendOnly = String(eliminarOverride).toLowerCase() === 'false';
    logToCargasConsole(
      appendOnly
        ? `Iniciando carga de ${totalListas} lista(s) sin borrar registros previos...`
        : `Iniciando carga de ${totalListas} lista(s) seleccionada(s)...`,
      "info"
    );
    showCustomToast(
      appendOnly
        ? `Iniciando carga sin borrar registros previos...`
        : `Iniciando carga de ${totalListas} lista(s)...`,
      "success"
    );

    let exitoCount = 0;
    let errorCount = 0;
    let totalProcesados = 0;
    let totalErroresReg = 0;

    for (let idx = 0; idx < totalListas; idx++) {
      const item = payload[idx];
      const numIndex = idx + 1;

      logToCargasConsole(`[${numIndex}/${totalListas}] Cargando ${item.file_name} | ${item.campaign} | ${item.calling_list || 'Base automática'}...`, "info");

      try {
        const responses = await eel.cargas_process_selected_files([item])();
        const res = responses && responses[0];

        if (res && res.response && res.response.success) {
          exitoCount++;
          setDetectedFileUploadStatus(item.file_name, true);
          const regTerminados = res.response.terminados || res.response.total || 0;
          const regErrores = res.response.error || 0;
          totalProcesados += regTerminados;
          totalErroresReg += regErrores;

          const msg = res.response.message || `carga exitosa: ${regTerminados} procesados | ${regErrores} con error | ${res.response.tiempo || 'N/A'}`;
          logToCargasConsole(`[${res.platform}] ${item.file_name}: ${regTerminados} registros. ${msg}`, "success");
        } else {
          errorCount++;
          const errMsg = res && res.response ? (res.response.error_msg || res.response.error) : "Error desconocido durante la carga";
          logToCargasConsole(`[${item.platform}] ${item.file_name}: ${errMsg}`, "error");
        }
      } catch (err) {
        errorCount++;
        logToCargasConsole(`[${item.platform}] ${item.file_name}: Error de transmisión - ${err}`, "error");
      }
    }

    logToCargasConsole(
      `Proceso finalizado: ${exitoCount} de ${totalListas} listas cargadas | ${totalProcesados} registros procesados | ${totalErroresReg} errores`,
      errorCount > 0 ? "warn" : "success"
    );

    showCustomToast(
      appendOnly
        ? `Carga sin borrar finalizada (${exitoCount}/${totalListas} exitosas).`
        : `Carga masiva finalizada (${exitoCount}/${totalListas} exitosas).`,
      errorCount > 0 ? "error" : "success"
    );
  } catch (error) {
    const detail = error && error.message ? error.message : String(error);
    logToCargasConsole(`Error inesperado durante la carga: ${detail}`, "error");
    showCustomToast("Error al procesar las cargas. Revisa la bitácora.", "error");
  } finally {
    setCargasProcessingState(false);
  }
}

async function cargasEjecutarLoteDiario() {
  if (isProcessingCargas) {
    showCustomToast("Ya hay una carga en curso. Espera a que termine.", "error");
    return;
  }

  setCargasProcessingState(true);

  try {
    logToCargasConsole("Buscando archivos de hoy con mapeo guardado...", "info");
    showCustomToast("Iniciando carga de listas mapeadas...", "success");
    const rawFiles = await eel.cargas_get_detected_files_summary()();
    const mappedItems = (rawFiles || []).filter(item =>
      item.has_db_mapping &&
      item.campaign &&
      (getNormalizedPlatform(item.platform) === 'GOCONTACT' || item.calling_list)
    );
    mappedItems.sort((a, b) => String(a.file_name || '').localeCompare(
      String(b.file_name || ''),
      undefined,
      { numeric: true, sensitivity: 'base' }
    ));

    if (mappedItems.length === 0) {
      logToCargasConsole("No hay listas con mapeo guardado para procesar hoy.", "warn");
      showCustomToast("No hay listas mapeadas para cargar hoy.", "error");
      return;
    }

    const totalListas = mappedItems.length;
    logToCargasConsole(`Listas mapeadas encontradas hoy: ${totalListas}.`, "info");

    mappedItems.forEach(item => {
      const platform = (item.platform || 'ENGAGE').toUpperCase();
      logToCargasConsole(
        `[MAPEO] Archivo: ${item.file_name} | Plataforma: ${platform} | Campaña: ${item.campaign} | Lista: ${item.calling_list || 'Base automática'}`,
        "warn"
      );
    });

    let exitoCount = 0;
    let errorCount = 0;
    let totalProcesados = 0;
    let totalErroresReg = 0;

    for (let idx = 0; idx < totalListas; idx++) {
      const item = mappedItems[idx];
      const numIndex = idx + 1;
      const platform = (item.platform || 'ENGAGE').toUpperCase();

      logToCargasConsole(`[${numIndex}/${totalListas}] Cargando ${item.file_name} | ${item.campaign} | ${item.calling_list || 'Base automática'}...`, "info");

      try {
        const responses = await eel.cargas_process_selected_files([item])();
        const res = responses && responses[0];

        if (res && res.response && res.response.success) {
          exitoCount++;
          setDetectedFileUploadStatus(item.file_name, true);
          const regTerminados = res.response.terminados || res.response.total || 0;
          const regErrores = res.response.error || 0;
          totalProcesados += regTerminados;
          totalErroresReg += regErrores;

          const msg = res.response.message || `carga exitosa: ${regTerminados} procesados | ${regErrores} con error | ${res.response.tiempo || 'N/A'}`;
          logToCargasConsole(`[${platform}] ${item.file_name}: ${regTerminados} registros. ${msg}`, "success");
        } else {
          errorCount++;
          const errMsg = res && res.response ? (res.response.error_msg || res.response.error) : "Error desconocido";
          logToCargasConsole(`[${platform}] ${item.file_name}: ${errMsg}`, "error");
        }
      } catch (err) {
        errorCount++;
        logToCargasConsole(`[${platform}] ${item.file_name}: Error de transmisión - ${err}`, "error");
      }
    }

    logToCargasConsole(
      `Lote diario finalizado: ${exitoCount} de ${totalListas} listas cargadas | ${totalProcesados} registros procesados | ${totalErroresReg} errores`,
      errorCount > 0 ? "warn" : "success"
    );

    showCustomToast(`Lote diario finalizado (${exitoCount}/${totalListas} listas cargadas).`, errorCount > 0 ? "error" : "success");

  } catch (err) {
    console.error("Error al ejecutar Lote Diario:", err);
    logToCargasConsole(`Error al procesar lote diario: ${err}`, "error");
    showCustomToast("Error crítico al procesar lote diario.", "error");
  } finally {
    setCargasProcessingState(false);
  }
}

function obtenerHoraLog(log) {
  // 1. Apuntar directamente al campo fecha_hora devuelto por Python
  const raw = log.fecha_hora;

  if (!raw) return '--:--:--';

  const str = String(raw).trim();

  // 2. Separar por el espacio "2026-10-14 11:03:41.205655"
  const partes = str.includes('T') ? str.split('T') : str.split(' ');
  
  if (partes.length > 1) {
    // 3. Tomar la parte del tiempo "11:03:41.205655" y cortar en el punto
    return partes[1].split('.')[0]; 
  }

  return str;
}

async function initCargasLogCalendar() {
  const inputFecha = document.getElementById('cargasLogFecha');
  if (inputFecha) {
    // Usar fecha local del equipo (evita desfaces de zona horaria por UTC con toISOString)
    const hoy = new Date();
    const year = hoy.getFullYear();
    const month = String(hoy.getMonth() + 1).padStart(2, '0');
    const day = String(hoy.getDate()).padStart(2, '0');
    const fechaLocal = `${year}-${month}-${day}`;

    inputFecha.value = fechaLocal;

    // Ejecutar la consulta inicial del día actual
    await consultarLogsPorFecha();
  }
}

async function consultarLogsPorFecha() {
  const inputFecha = document.getElementById('cargasLogFecha');
  if (!inputFecha || !inputFecha.value) return;

  const fechaSeleccionada = inputFecha.value;
  const tbody = document.getElementById('cargasHistoryTableBody');
  if (tbody) {
    tbody.innerHTML = '<tr class="cargas-history-empty"><td colspan="7">Consultando historial...</td></tr>';
  }
  logToCargasConsole(`Consultando historial de PostgreSQL del ${fechaSeleccionada}...`, "info");

  try {
    const logs = await eel.cargas_get_db_logs(fechaSeleccionada)();
    cargasHistoryLogs = Array.isArray(logs)
      ? [...logs].sort((a, b) => String(b.fecha_hora || '').localeCompare(String(a.fecha_hora || '')))
      : [];
    filterCargasHistory();
    logToCargasConsole(
      `Historial del ${fechaSeleccionada}: ${cargasHistoryLogs.length} evento(s).`,
      cargasHistoryLogs.length ? 'success' : 'warn'
    );
  } catch (error) {
    console.error("Error al obtener logs:", error);
    cargasHistoryLogs = [];
    const countIds = ['cargasLogCount', 'cargasLogSuccessCount', 'cargasLogWarningCount', 'cargasLogErrorCount'];
    countIds.forEach(id => {
      const element = document.getElementById(id);
      if (element) element.textContent = '0';
    });
    if (tbody) {
      tbody.innerHTML = '<tr class="cargas-history-empty is-error"><td colspan="7">No se pudo consultar la bitácora. Revisa la conexión con PostgreSQL.</td></tr>';
    }
    logToCargasConsole(`Error de comunicación con la base de datos: ${error}`, "error");
  }
}

// Inicializar al cargar el DOM
document.addEventListener('DOMContentLoaded', () => {
  const tbody = document.getElementById('staging-table-body');
  if (tbody) {
    tbody.addEventListener('change', event => {
      if (event.target.matches('.cargas-file-checkbox')) updateCargasSelection();
    });
  }
  updateCargasSelection();
  loadDetectedFiles();
  initCargasLogCalendar();
});