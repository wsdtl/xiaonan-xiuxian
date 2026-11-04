(function () {
  "use strict";

  var data = window.CHARACTER_DATA;
  if (!data) return;

  var SECTIONS = [
    { key: "功法", label: "功法", note: "主动 · 六式" },
    { key: "真意", label: "真意", note: "被动 · 六式" },
    { key: "气机", label: "气机", note: "固定属性 · 六式" }
  ];
  var ELEMENTS = ["木", "火", "土", "金", "水"];

  var $ = function (selector) { return document.querySelector(selector); };

  var esc = function (value) {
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

  var levelLabel = function (variant) {
    if (variant.levelRange && variant.levelRange.length === 2) {
      return variant.levelRange[0] + "–" + variant.levelRange[1];
    }
    return "Lv." + variant.level;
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
    return Object.keys(value).map(function (key) {
      return key + "：" + formatItem(value[key]);
    }).join(" / ");
  };

  var avatarUrl = function (variant) {
    if (variant.avatarMode === "qq" && variant.qq) {
      return "https://q.qlogo.cn/g?b=qq&nk=" + encodeURIComponent(variant.qq) + "&s=640";
    }
    return variant.avatar || "";
  };

  var rows = function (items) {
    return items.map(function (pair) {
      return '<div class="row"><span class="label">' + esc(pair[0]) +
        '</span><span class="value">' + esc(pair[1]) + '</span></div>';
    }).join("");
  };

  var renderVariants = function () {
    $("#variants").innerHTML = data.variants.map(function (variant, index) {
      return '<button class="variant-btn" type="button" role="tab" data-index="' + index +
        '" aria-selected="' + (index === 0 ? "true" : "false") + '">' +
        esc(variant.kind + " · " + variant.name) + '</button>';
    }).join("");
    $("#variants").addEventListener("click", function (event) {
      var button = event.target.closest(".variant-btn");
      if (!button) return;
      renderVariant(Number(button.dataset.index));
    });
  };

  var renderSkills = function (variant) {
    var panel = $("#skills");
    if (!variant.build) {
      panel.hidden = true;
      return;
    }
    panel.hidden = false;
    $("#skill-groups").innerHTML = SECTIONS.map(function (section) {
      var cards = data.sections[section.key] || [];
      return '<div class="skill-group">' +
        '<div class="skill-group-head"><strong>' + esc(section.label) + ' · 六式</strong><span>' +
          esc(section.note) + '</span></div>' +
        cards.map(function (card) {
          var lines = (card.ruleLines || []).filter(function (line) { return String(line || "").trim(); });
          return '<div class="skill-row">' +
            '<div class="skill-name"><strong>' + esc(card.name) + '</strong><span>' +
              esc(section.key + " · " + card.type) + '</span></div>' +
            '<div class="skill-text">' +
              '<p class="skill-flavor">' + esc(cleanDescription(card.description)) + '</p>' +
              lines.map(function (line) { return '<p>' + esc(line) + '</p>'; }).join("") +
            '</div>' +
          '</div>';
        }).join("") +
      '</div>';
    }).join("");
  };

  var renderEnemy = function (variant) {
    var panel = $("#enemy-meta");
    var visible = variant.kind === "敌人" || variant.kind === "灵兽";
    panel.hidden = !visible;
    if (!visible) return;
    $("#enemy-rows").innerHTML = rows([
      ["等级区间", variant.levelRange ? variant.levelRange.join("–") : "未记录"],
      ["权重", variant.weight == null ? "未记录" : variant.weight],
      ["角色规则", variant.roleRule || "未记录"],
      ["种族", variant.race || "无"],
      ["性别", variant.gender || "未记录"],
      ["本命武器", variant.weapon || "无"],
      ["构筑", variant.build || "无"],
      ["掉落", formatMap(variant.drops)],
      ["交锋所得", formatMap(variant.encounter)]
    ]);
  };

  var renderVariant = function (index) {
    var variant = data.variants[index];
    if (!variant) return;

    document.title = variant.name + " · 仙籍";

    $("#name").textContent = variant.name;
    $("#description").textContent = variant.description;
    $("#meta").innerHTML = [
      ["种族", variant.race || "无"],
      ["性别", variant.gender || "未记录"],
      ["等级", levelLabel(variant)],
      ["构筑", variant.build || "无"],
      ["本命武器", variant.weapon || "无"]
    ].map(function (pair) {
      return "<span>" + esc(pair[0]) + " · <b>" + esc(pair[1]) + "</b></span>";
    }).join("");

    var img = $("#avatar");
    var src = avatarUrl(variant);
    var portrait = img.parentElement;
    portrait.classList.remove("is-fallback");
    img.alt = variant.name + "头像";
    $("#avatar-fallback").textContent = String(variant.name || "?").slice(0, 1);
    if (!src) {
      portrait.classList.add("is-fallback");
      img.hidden = true;
      img.removeAttribute("src");
    } else {
      img.hidden = false;
      img.onerror = function () {
        portrait.classList.add("is-fallback");
        img.hidden = true;
      };
      img.src = src;
    }

    var stats = variant.stats || [];
    $("#quick-stats").innerHTML = stats.slice(0, 3).map(function (stat) {
      return '<div class="quick-stat"><span>' + esc(stat.label) + '</span><strong>' +
        esc(stat.value) + '</strong></div>';
    }).join("");

    $("#progress-rows").innerHTML = rows([
      ["等级", levelLabel(variant)],
      ["种族", variant.race || "无"],
      ["性别", variant.gender || "未记录"],
      ["构筑", variant.build || "无"],
      ["本命武器", variant.weapon || "无"],
      ["角色规则", variant.roleRule || "无"]
    ]);

    $("#stats-rows").innerHTML = rows(stats.map(function (stat) {
      return [stat.label, stat.value];
    }));
    $("#root-note").textContent = variant.fiveNote || (variant.fiveElements ? "实例根性" : "未实例化");
    if (variant.fiveElements) {
      $("#root-values").innerHTML = ELEMENTS.map(function (element) {
        return '<div class="root-value"><span>' + esc(element) + '</span><b>' +
          esc(variant.fiveElements[element]) + '</b></div>';
      }).join("");
    } else {
      $("#root-values").innerHTML = '<p class="root-empty">' +
        esc(variant.fiveNote || "当前没有五行根性。") + '</p>';
    }

    $("#growth-note").textContent = variant.kind === "灵兽" ? "灵兽每级" : "修士每级";
    $("#growth-rows").innerHTML = (variant.growth || []).length
      ? rows(variant.growth.map(function (item) { return [item.label, "+" + item.value]; }))
      : '<p class="root-empty">当前没有每级成长字段。</p>';

    renderSkills(variant);
    renderEnemy(variant);

    Array.prototype.forEach.call(document.querySelectorAll(".variant-btn"), function (button) {
      button.setAttribute("aria-selected", button.dataset.index === String(index) ? "true" : "false");
    });
  };

  renderVariants();
  var requested = Number(new URLSearchParams(window.location.search).get("variant"));
  var initial = Number.isInteger(requested) && requested >= 0 && requested < data.variants.length
    ? requested
    : Math.min(1, data.variants.length - 1);
  renderVariant(initial);
})();
