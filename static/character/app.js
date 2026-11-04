(function () {
  "use strict";

  var data = window.CHARACTER_DATA;
  if (!data) return;

  var SECTIONS = [
    {
      key: "功法",
      id: "gongfa",
      index: "02",
      english: "ACTIVE · SIX FORMS",
      title: "功法",
      copy: "起手、连段与收势；六式构成她的主动节奏。"
    },
    {
      key: "真意",
      id: "zhenyi",
      index: "03",
      english: "PASSIVE · SIX FORMS",
      title: "真意",
      copy: "不主动出手，只在雨声与光隙之间改判。"
    },
    {
      key: "气机",
      id: "qiji",
      index: "04",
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

  var renderAffinity = function (variant) {
    var values = variant.fiveElements;
    var note = variant.fiveNote || (values ? "实例根性" : "未实例化");
    $("#affinity-note").textContent = note;

    if (!values) {
      $("#affinity-body").innerHTML =
        '<p class="affinity-empty">当前没有实例根性。' + escapeHtml(note) + "。</p>";
      return;
    }

    $("#affinity-body").innerHTML = ELEMENTS.map(function (element) {
      var value = Number(values[element]);
      if (!Number.isFinite(value)) value = 0;
      var width = Math.max(0, Math.min(100, value));
      return (
        '<div class="affinity-item" data-element="' + escapeHtml(element) + '">' +
          '<div class="affinity-row"><span>' + escapeHtml(element) + '</span><b>' +
            escapeHtml(formatNumber(value)) + '</b></div>' +
          '<div class="affinity-bar" role="img" aria-label="' + escapeHtml(element + "根性 " + value) + '">' +
            '<i style="width:' + width + '%"></i>' +
          '</div>' +
        '</div>'
      );
    }).join("");
  };

  var renderVariant = function (index) {
    var variant = data.variants[index];
    if (!variant) return;

    var kindLabel = variant.kind + "档案";
    document.title = variant.name + " · 角色档案";
    document.documentElement.dataset.variant = variant.kind;

    $("#crumb-kind").textContent = variant.kind;
    $("#hero-kind").textContent = kindLabel;
    $("#hero-build").textContent = data.build;
    $("#hero-name").textContent = variant.name;
    $("#hero-description").textContent = variant.description;
    $("#hero-id").textContent = "NO. " + variant.id;
    $("#rail-name").textContent = variant.name;
    $("#rail-meta").textContent = variant.race + " · Lv." + variant.level;

    var chips = [
      ["种族", variant.race],
      ["性别", variant.gender],
      ["等级", "Lv." + variant.level],
      ["构筑", data.build]
    ];
    if (variant.preview) chips.push(["来源", "玩家预览"]);
    $("#hero-chips").innerHTML = chips
      .map(function (pair) {
        return '<span class="chip">' + escapeHtml(pair[0] + " · ") + "<b>" + escapeHtml(pair[1]) + "</b></span>";
      })
      .join("");

    $("#stats").innerHTML = statsHtml(variant.stats || []);
    renderAffinity(variant);
    setAvatar($("#hero-avatar"), $("#hero-avatar-fallback"), variant);
    setAvatar($("#rail-avatar"), $("#rail-avatar-fallback"), variant);

    $("#weapon-name").textContent = variant.weapon || "—";
    $("#weapon-owner").textContent = "器随" + variant.name + "，雨声不入鞘。";
    $("#weapon-owner-name").textContent = variant.name;
    $("#weapon-build").textContent = data.build;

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

  var renderTrinity = function () {
    $("#trinity").innerHTML = SECTIONS
      .map(function (section) {
        var count = (data.sections[section.key] || []).length;
        return (
          '<a class="trinity-card" href="#' + section.id + '" data-mark="' + section.key.slice(0, 1) + '">' +
            '<div class="trinity-top"><span>' + escapeHtml(section.english) + '</span><strong>' +
              String(count).padStart(2, "0") + "式</strong></div>" +
            '<h3>' + escapeHtml(section.title) + '</h3>' +
            '<p>' + escapeHtml(section.copy) + '</p>' +
            '<div class="trinity-meter" aria-hidden="true">' +
              new Array(count + 1).join("<i></i>") +
            "</div>" +
          "</a>"
        );
      })
      .join("");
  };

  var cardHtml = function (section, card, index) {
    var attrs = card.attrs ? attrsHtml(card.attrs) : "";
    return (
      '<button class="ability-card" type="button" data-section="' + section.key +
        '" data-number="' + escapeHtml(card.number) + '" data-index="' + index +
        '" aria-label="查看' + escapeHtml(section.key + " " + card.name) + '">' +
        '<div class="card-top">' +
          '<span class="card-type">' + escapeHtml(card.type) + '</span>' +
          '<span class="card-index">' + String(index + 1).padStart(2, "0") + '</span>' +
        '</div>' +
        '<h3>' + escapeHtml(card.name) + '</h3>' +
        '<p>' + escapeHtml(cleanDescription(card.description)) + '</p>' +
        '<div class="card-bottom">' +
          '<div>' + attrs + '</div>' +
          '<span class="card-open">展卷 →</span>' +
        '</div>' +
      '</button>'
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

  var renderBuildCounts = function () {
    var total = 0;
    var items = SECTIONS.map(function (section) {
      var count = (data.sections[section.key] || []).length;
      total += count;
      return (
        '<span class="build-count"><strong>' + String(count).padStart(2, "0") +
          '</strong><span>' + escapeHtml(section.title) + '</span></span>'
      );
    });
    $("#build-counts").innerHTML = items.join("");
    var totalNode = $(".summary-heading .summary-mark");
    if (totalNode) totalNode.textContent = "共 " + total + " 式";
  };

  var renderModal = function (sectionKey, cardIndex) {
    var cards = data.sections[sectionKey] || [];
    var card = cards[cardIndex];
    if (!card) return;
    $("#modal-eyebrow").textContent = sectionKey + " · " + card.number + " · " + card.type;
    $("#modal-title").textContent = card.name;
    $("#modal-desc").textContent = cleanDescription(card.description);
    $("#modal-attrs").innerHTML = card.attrs ? attrsHtml(card.attrs) : "";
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
  renderTrinity();
  renderSections();
  renderBuildCounts();
  renderVariant(initialVariant);
  setupModal();
  setupScrollSpy();

})();
