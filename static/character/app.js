(function () {
  "use strict";

  var data = window.CHARACTER_DATA;
  if (!data) return;

  var SECTIONS = [
    {
      key: "功法",
      id: "gongfa",
      index: "01",
      english: "ACTIVE · SIX FORMS",
      title: "功法",
      copy: "起手、连段与收势；六式构成她的主动节奏。"
    },
    {
      key: "真意",
      id: "zhenyi",
      index: "02",
      english: "PASSIVE · SIX FORMS",
      title: "真意",
      copy: "不主动出手，只在雨声与光隙之间改判。"
    },
    {
      key: "气机",
      id: "qiji",
      index: "03",
      english: "STATIC · SIX FORMS",
      title: "气机",
      copy: "固定属性，不随战斗轮次改变。"
    }
  ];

  var ELEMENTS = ["木", "火", "土", "金", "水"];

  var $ = function (selector) {
    return document.querySelector(selector);
  };

  var escapeHtml = function (value) {
    return String(value == null ? "" : value)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  };

  var cleanDescription = function (value) {
    return String(value || "").replace(/^此为《[^》]+》[^。]+。/, "").trim();
  };

  var formatNumber = function (value) {
    return typeof value === "number" ? String(value) : String(value == null ? "" : value);
  };

  var formatAttrValue = function (value) {
    if (typeof value === "number") {
      return (value > 0 ? "+" : "") + value;
    }
    return String(value);
  };

  var avatarUrl = function (variant) {
    if (variant.avatarMode === "qq" && variant.qq) {
      return "https://q.qlogo.cn/g?b=qq&nk=" + encodeURIComponent(variant.qq) + "&s=640";
    }
    return variant.avatar || "";
  };

  var setAvatar = function (image, fallback, variant) {
    var wrap = image.parentElement;
    var source = avatarUrl(variant);
    wrap.classList.remove("is-fallback");
    image.alt = variant.name + "头像";
    image.referrerPolicy = "no-referrer";
    fallback.textContent = String(variant.name || "?").slice(0, 1);
    if (!source) {
      wrap.classList.add("is-fallback");
      image.hidden = true;
      image.removeAttribute("src");
      return;
    }
    image.hidden = false;
    image.onerror = function () {
      wrap.classList.add("is-fallback");
      image.hidden = true;
    };
    image.src = source;
  };

  var statsHtml = function (stats) {
    return stats
      .map(function (stat) {
        return (
          '<div class="stat">' +
            '<span class="stat-label">' + escapeHtml(stat.label) + '</span>' +
            '<strong class="stat-value">' + escapeHtml(formatNumber(stat.value)) + '</strong>' +
          '</div>'
        );
      })
      .join("");
  };

  var attrsHtml = function (attrs) {
    if (!attrs || !Object.keys(attrs).length) return "";
    return (
      '<div class="attrs">' +
        Object.keys(attrs)
          .map(function (key) {
            return (
              '<span class="attr"><span>' + escapeHtml(key) + '</span><b>' +
                escapeHtml(formatAttrValue(attrs[key])) +
              '</b></span>'
            );
          })
          .join("") +
      '</div>'
    );
  };

  var radarPoint = function (index, radius) {
    var angle = -Math.PI / 2 + (Math.PI * 2 / ELEMENTS.length) * index;
    return [110 + Math.cos(angle) * radius, 100 + Math.sin(angle) * radius];
  };

  var radarPolygon = function (ratio) {
    return ELEMENTS.map(function (_, index) {
      return radarPoint(index, 64 * ratio).map(function (value) {
        return value.toFixed(1);
      }).join(",");
    }).join(" ");
  };

  var renderAffinity = function (variant) {
    var values = variant.fiveElements;
    var note = variant.fiveNote || (values ? "实例根性" : "未实例化");
    var total = 0;
    $("#affinity-summary-note").textContent = note;

    var shape = ELEMENTS.map(function (_, index) {
      return radarPoint(index, 0).map(function (value) { return value.toFixed(1); }).join(",");
    }).join(" ");
    if (values) {
      total = ELEMENTS.reduce(function (sum, element) {
        var value = Number(values[element]);
        return sum + (Number.isFinite(value) ? value : 0);
      }, 0);
      shape = ELEMENTS.map(function (element, index) {
        var value = Number(values[element]);
        if (!Number.isFinite(value)) value = 0;
        return radarPoint(index, 64 * Math.max(0, Math.min(100, value)) / 100)
          .map(function (coordinate) { return coordinate.toFixed(1); })
          .join(",");
      }).join(" ");
    }

    var axes = ELEMENTS.map(function (element, index) {
      var point = radarPoint(index, 64);
      var label = radarPoint(index, 82);
      return (
        '<line class="radar-axis" x1="110" y1="100" x2="' + point[0].toFixed(1) + '" y2="' + point[1].toFixed(1) + '" />' +
        '<text class="radar-label" x="' + label[0].toFixed(1) + '" y="' + label[1].toFixed(1) + '">' +
          escapeHtml(element) + '</text>'
      );
    }).join("");

    var rings = [0.25, 0.5, 0.75, 1].map(function (ratio) {
      return '<polygon class="radar-ring" points="' + radarPolygon(ratio) + '" />';
    }).join("");

    $("#affinity-radar").innerHTML =
      '<g class="radar-grid">' + rings + axes + '</g>' +
      '<polygon class="radar-shape" points="' + shape + '" />' +
      ELEMENTS.map(function (element, index) {
        var value = values ? Number(values[element]) : 0;
        if (!Number.isFinite(value)) value = 0;
        var point = radarPoint(index, 64 * Math.max(0, Math.min(100, value)) / 100);
        return '<circle class="radar-dot" cx="' + point[0].toFixed(1) + '" cy="' + point[1].toFixed(1) + '" r="2.5" />';
      }).join("");
    $("#affinity-radar").setAttribute(
      "aria-label",
      values
        ? "五行根性：" + ELEMENTS.map(function (element) { return element + values[element]; }).join("、")
        : "五行根性：" + note
    );

    $("#affinity-summary-values").innerHTML = ELEMENTS.map(function (element) {
      var value = values && Number.isFinite(Number(values[element])) ? formatNumber(values[element]) : "—";
      return '<span data-element="' + escapeHtml(element) + '"><i></i>' + escapeHtml(element) + "<b>" + escapeHtml(value) + "</b></span>";
    }).join("");
    $("#affinity-radar").classList.toggle("is-empty", !values);
    $("#affinity-summary").classList.toggle("is-empty", !values);
    $("#affinity-radar").setAttribute("data-total", String(total));
  };

  var levelLabel = function (variant) {
    if (variant.levelRange && variant.levelRange.length === 2) {
      return variant.levelRange[0] + "–" + variant.levelRange[1];
    }
    return "Lv." + variant.level;
  };

  var formatRange = function (value) {
    if (Array.isArray(value)) return value[0] + "–" + value[1];
    return String(value == null ? "未记录" : value);
  };

  var formatItem = function (value) {
    if (Array.isArray(value)) {
      var numeric = value.every(function (item) { return typeof item === "number"; });
      return value.join(numeric ? "–" : "、");
    }
    return String(value == null ? "未记录" : value);
  };

  var formatMap = function (value) {
    if (!value || !Object.keys(value).length) return "无";
    return Object.keys(value)
      .map(function (key) {
        return key + "：" + formatItem(value[key]);
      })
      .join(" / ");
  };

  var renderGrowth = function (variant) {
    var growth = variant.growth || [];
    var note = variant.kind === "灵兽" ? "灵兽每级成长" : "修士每级成长";
    $("#growth-note").textContent = note;
    if (!growth.length) {
      $("#growth-body").innerHTML = '<p class="affinity-empty">当前没有每级成长字段。</p>';
      return;
    }
    $("#growth-body").innerHTML = growth
      .map(function (item) {
        return (
          '<div class="growth-item">' +
            '<span>' + escapeHtml(item.label) + '</span>' +
            '<b>+' + escapeHtml(formatNumber(item.value)) + '</b>' +
            '<small>每级</small>' +
          '</div>'
        );
      })
      .join("");
  };

  var renderMeta = function (variant) {
    var section = $("#enemy-meta");
    var meta = variant.meta || {};
    var visible = variant.kind === "敌人" || variant.kind === "灵兽";
    section.hidden = !visible;
    if (!visible) return;
    var rows = [
      ["等级区间", meta.levelRange ? formatRange(meta.levelRange) : "未记录"],
      ["权重", meta.weight == null ? "未记录" : meta.weight],
      ["角色规则", meta.roleRule || "未记录"],
      ["种族", meta.race || "无"],
      ["性别", meta.gender || "未记录"],
      ["本命武器", meta.weapon || "无"],
      ["构筑", meta.build || "无"],
      ["掉落", formatMap(variant.drops)],
      ["交锋所得", formatMap(variant.encounter)],
    ];
    $("#enemy-meta-note").textContent = variant.kind === "灵兽" ? "灵兽 · 无构筑" : "敌方修士";
    $("#enemy-meta-body").innerHTML = rows
      .map(function (pair) {
        return '<div class="meta-row"><span>' + escapeHtml(pair[0]) + '</span><strong>' + escapeHtml(pair[1]) + '</strong></div>';
      })
      .join("");
  };

  var renderVariant = function (index) {
    var variant = data.variants[index];
    if (!variant) return;

    var kindLabel = variant.kind + "档案";
    document.title = variant.name + " · 角色档案";
    document.documentElement.dataset.variant = variant.kind;

    $("#crumb-kind").textContent = variant.kind;
    $("#hero-kind").textContent = kindLabel;
    $("#hero-build").textContent = variant.build || "无构筑";
    $("#hero-name").textContent = variant.name;
    $("#hero-description").textContent = variant.description;
    $("#hero-id").textContent = "NO. " + variant.id;

    var chips = [];
    if (variant.race) chips.push(["种族", variant.race]);
    chips.push(["性别", variant.gender || "未记录"]);
    chips.push(["等级", levelLabel(variant)]);
    if (variant.build) chips.push(["构筑", variant.build]);
    if (variant.preview) chips.push(["来源", "玩家预览"]);
    $("#hero-chips").innerHTML = chips
      .map(function (pair) {
        return '<span class="chip">' + escapeHtml(pair[0] + " · ") + "<b>" + escapeHtml(pair[1]) + "</b></span>";
      })
      .join("");

    $("#stats").innerHTML = statsHtml(variant.stats || []);
    $("#stats").classList.toggle("stats-six", (variant.stats || []).length > 5);
    renderAffinity(variant);
    renderGrowth(variant);
    renderMeta(variant);
    setAvatar($("#hero-avatar"), $("#hero-avatar-fallback"), variant);

    var hasBuild = Boolean(variant.build);
    $("#sections").hidden = !hasBuild;
    $("#weapon").hidden = !variant.weapon;
    Array.prototype.forEach.call(document.querySelectorAll('.mobile-tabs a[href^="#"]'), function (link) {
      var target = link.getAttribute("href");
      if (target === "#gongfa" || target === "#zhenyi" || target === "#qiji") link.hidden = !hasBuild;
      if (target === "#weapon") link.hidden = !variant.weapon;
    });
    $("#weapon-name").textContent = variant.weapon || "—";
    $("#weapon-owner").textContent = variant.weapon ? "器随" + variant.name + "。" : "无本命武器。";
    $("#weapon-owner-name").textContent = variant.name;
    $("#weapon-build").textContent = variant.build || "无构筑";

    var buttons = document.querySelectorAll(".variant-btn");
    Array.prototype.forEach.call(buttons, function (button) {
      button.setAttribute("aria-selected", button.dataset.variant === String(index) ? "true" : "false");
    });
    window.activeVariant = index;
  };

  var renderVariantSwitch = function () {
    $("#variant-switch").innerHTML = data.variants
      .map(function (variant, index) {
        return (
          '<button class="variant-btn" type="button" role="tab" data-variant="' + index + '" aria-selected="' +
            (index === 0 ? "true" : "false") + '">' +
            escapeHtml(variant.kind + " · " + variant.name) +
          "</button>"
        );
      })
      .join("");

    $("#variant-switch").addEventListener("click", function (event) {
      var button = event.target.closest(".variant-btn");
      if (!button) return;
      renderVariant(Number(button.dataset.variant));
    });
  };

  var cardHtml = function (section, card, index) {
    var attrs = card.attrs ? attrsHtml(card.attrs) : "";
    var rules = (card.ruleLines || []).filter(function (line) {
      return String(line || "").trim();
    });
    return (
      '<article class="ability-card" data-number="' + escapeHtml(card.number) + '">' +
        '<div class="card-top">' +
          '<span class="card-type">' + escapeHtml(card.type) + '</span>' +
          '<span class="card-index">' + String(index + 1).padStart(2, "0") + '</span>' +
        '</div>' +
        '<h3>' + escapeHtml(card.name) + '</h3>' +
        '<p class="card-flavor">' + escapeHtml(cleanDescription(card.description)) + '</p>' +
        '<div class="card-rules">' +
          rules.map(function (line) { return '<p>' + escapeHtml(line) + '</p>'; }).join("") +
        '</div>' +
        '<div class="card-bottom">' +
          '<div>' + attrs + '</div>' +
        '</div>' +
      '</article>'
    );
  };

  var renderSections = function () {
    $("#sections").innerHTML = SECTIONS
      .map(function (section) {
        var cards = data.sections[section.key] || [];
        return (
          '<section id="' + section.id + '" class="section-block" aria-labelledby="' + section.id + '-title">' +
            '<div class="section-heading">' +
              '<span class="section-index">' + section.index + '</span>' +
              '<div class="section-heading-copy">' +
                '<p class="eyebrow">' + escapeHtml(section.english) + '</p>' +
                '<h2 id="' + section.id + '-title">' + escapeHtml(section.title) + '</h2>' +
                '<p>' + escapeHtml(section.copy) + '</p>' +
              '</div>' +
              '<span class="section-count">' + String(cards.length).padStart(2, "0") + '</span>' +
            '</div>' +
            '<div class="card-grid">' +
              cards.map(function (card, index) {
                return cardHtml(section, card, index);
              }).join("") +
            '</div>' +
          '</section>'
        );
      })
      .join("");
  };

  var renderModal = function (sectionKey, cardIndex) {
    var cards = data.sections[sectionKey] || [];
    var card = cards[cardIndex];
    if (!card) return;
    $("#modal-eyebrow").textContent = sectionKey + " · " + card.number + " · " + card.type;
    $("#modal-title").textContent = card.name;
    $("#modal-desc").textContent = cleanDescription(card.description);
    $("#modal-attrs").innerHTML = card.attrs ? attrsHtml(card.attrs) : "";
    var lines = (card.ruleLines || []).filter(function (line) {
      return String(line || "").trim();
    });
    $("#modal-rules").innerHTML = lines.length
      ? lines.map(function (line) { return "<p>" + escapeHtml(line) + "</p>"; }).join("")
      : '<p class="rule-empty">规则正文暂未生成。</p>';
    var unknown = card.ruleUnknown || [];
    var unknownNode = $("#modal-unknown");
    unknownNode.hidden = !unknown.length;
    unknownNode.textContent = unknown.length ? "未支持项：" + unknown.join("、") : "";
    var modal = $("#card-modal");
    modal.hidden = false;
    document.body.style.overflow = "hidden";
    $(".modal-close").focus();
  };

  var closeModal = function () {
    var modal = $("#card-modal");
    if (!modal || modal.hidden) return;
    modal.hidden = true;
    document.body.style.overflow = "";
  };

  var setupModal = function () {
    $("#sections").addEventListener("click", function (event) {
      var card = event.target.closest(".ability-card");
      if (!card) return;
      renderModal(card.dataset.section, Number(card.dataset.index));
    });

    $("#card-modal").addEventListener("click", function (event) {
      if (event.target.closest("[data-close-modal]")) closeModal();
    });

    document.addEventListener("keydown", function (event) {
      if (event.key === "Escape") closeModal();
    });
  };

  var setupScrollSpy = function () {
    var links = Array.prototype.slice.call(document.querySelectorAll('.rail-nav a[href^="#"], .mobile-tabs a[href^="#"]'));
    if (!links.length || !("IntersectionObserver" in window)) return;

    var byId = {};
    links.forEach(function (link) {
      var id = link.getAttribute("href").slice(1);
      if (!byId[id]) byId[id] = [];
      byId[id].push(link);
    });

    var observer = new IntersectionObserver(
      function (entries) {
        entries.forEach(function (entry) {
          if (!entry.isIntersecting) return;
          var id = entry.target.id;
          links.forEach(function (link) {
            link.classList.toggle("is-active", link.getAttribute("href") === "#" + id);
          });
        });
      },
      { rootMargin: "-18% 0px -68% 0px", threshold: 0 }
    );

    Object.keys(byId).forEach(function (id) {
      var target = document.getElementById(id);
      if (target) observer.observe(target);
    });
  };

  var requested = Number(new URLSearchParams(window.location.search).get("variant"));
  var initialVariant = Number.isInteger(requested) && requested >= 0 && requested < data.variants.length
    ? requested
    : 0;

  renderVariantSwitch();
  renderSections();
  renderVariant(initialVariant);
  setupScrollSpy();

})();
