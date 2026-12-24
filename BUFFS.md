# BUFFS.md — 流亡者 (tesrpg) 增益效果總盤點

> **這是一份「參考目錄」**(catalog,非設計憲法):把全遊戲所有增益/減益依來源層整理、附實際數值,方便查閱與平衡盤點。
> **本檔按「來源層橫切」**(所有增益依層羅列);若要「按 build 縱切」(一條構築走完所有層+分支取捨)見 [build.md](build.md)。
> 真實來源(single source of truth)仍是程式碼(`tesrpg/systems/*.py`、`tesrpg/formulas.py`)與資料(`tesrpg/data/*.json`);
> 數值有疑義以程式常數/JSON 為準。鐵律本體見 [handoff.md](handoff.md) §3(R05/R07/R11/R14/R15/R20/R21/R25/R26)、設計理念見 [DESIGN.md](DESIGN.md)。
> 末次盤點:2026-06-16(煉金深化 Phase 1 限時增益藥水 `potion_*` 層〔§⑥/R30〕+ Phase 2 毒劑深化五毒型〔§⑥/R31〕+ Phase 3 效果揭露〔R32,純資訊層、零數值影響〕)。改增益常數後請順手更新本檔。

---

> 全部增益依「來源層」分六大類。標記:🔴=碰戰鬥/偷襲紅線、★=同類唯一/設計重點、▼=減益(懲罰)。
> 疊加術語:**獨立層**=寫入專屬 `*_bonus` 欄、聚合於 `attr()/skill()/entity_resist()` 直接相加、絕不寫回 base;**聚合相加**=同 dict 累加;**取最強**=max/min(防暴衝);**一次性**=即時非持續。

---

## ① 永久身分層(獨立疊加層,聚合於 attr()/skill()/entity_resist();絕不寫回 base)

四層彼此**獨立相加**(達貢非詛咒可與吸血/狼人並存;吸血與狼人因疾病免疫互斥)。

### 吸血鬼(階級隨「未進食天數」動態 0→3;進食歸 T0,每 2 日 +1 階,夾 MAX_STAGE=3)
| 子層 | kind | 數值(T1/T2/T3) | 備註 |
|---|---|---|---|
| `vampire_attr_bonus` | 屬性 | str/speed/willpower 各 +5/+10/+15(stg×5) | T0 不給屬性;str→武傷+max_fatigue |
| `vampire_skill_bonus` | 技能 | sneak/illusion 各 +5/+10/+15 | ★唯一餵 sneak 技能的身分層;加潛行命中/門檻**非**偷襲倍率 |
| `vampire_resist` | 抗性 | disease +100(各階恆有含T0)、frost +10/+20/+30、**fire −10/−20/−30(弱點▼)** | fire/frost 吃 magic 管線(R14);disease 100=免疫(故與狼人互斥) |
| 無血肉(不死身,2026-12-11) | 免疫 | 撕裂傷掛不上(怪物 on_hit 流血 DoT:棕熊 / 沼澤巨鱷 / 刀刃密探等 7 招);怪物天生吸血(汲血爪擊)汲不到你 | 已轉化(`is_vampire`)才有,吸血熱潛伏期仍是活人;`combat._bloodless` 單一出處,不寫 attr / resist 層;狼人 / 獸形 / 其餘種族有血 |
| 陽光灼傷▼ | 懲罰 | SUN_DMG=1.5×日照時×階(stg≥1,地城遮蔽) | 戶外懲罰非戰鬥增益 |
| 夜視(R56) | 情境 | 夜間潛近 +0.05×階 / 旅行迴避 +0.04×階(僅夜晚·讀快取 stage) | 陽光的鏡像(日損夜利);非戰鬥數值·折入 stealth approach_bonus |
| 社交魅惑(R56) | 情境 | persuade/talk_down +0.10(任一階·vampire-only) | 逆補階級 shun 社交懲罰·沿用既有夾限 |
| 偽裝(R56) | 功能 | 穿滿 `nightshade` 四件套裝(disguise 旗)→ 城內不被識破圍捕/shun | 非數值;`is_disguised` 覆寫 manhunt/shun/attitude·requires_vampire |

### 狼人(獸血階 tier 0→4,門檻累計吞噬 FEED_TIERS=[10,25,50,100];限獸形中)
| 子層 | kind | 數值(T0→T4) | 備註 |
|---|---|---|---|
| `werewolf_attr_bonus` | 屬性 | str 25→42 / endurance 40→70 / speed 15→20 / agility 10→14 | 🔴str 巨幅放近戰,但**獸形 sneak_attack=False**(結構免疫刺客紅線) |
| `werewolf_health_bonus` | 資源上限 | +80/100/120/140/160(直接加 max_health) | 脫甲後靠血量扛傷;吞噬回血 beast_health//2 |
| BEAST_ARMOR | 減傷 | ★固定 4(不隨 tier 成長) | 刻意微薄;靠血量非護甲 |
| `werewolf_resist` | 抗性 | disease +100(人形也保留) | 人形 afflicted 唯一加成;免疫=不被吸血感染 |
| **結構性權衡** | — | 獸形**脫去整套裝備/附魔/淬鍊/法術/格擋** | 用獸力換掉 equip_* 全部層;revert 力竭 −30 體力 |

> tier≥2 解鎖恫嚇之嚎(HOWL_FATIGUE=25,FEAR 2 回合,solo boss 高機率抵抗(R44));獸爪額外傷 _TIER_CLAW=[0,1,2,3,4]。

### 斯庫瑪 / 月糖(限時亢奮;★刻意不碰 strength/sneak/武傷以避刺客紅線)
| 子層 | kind | 數值 | scope |
|---|---|---|---|
| 斯庫瑪亢奮 `skooma_attr_bonus` | 屬性 | speed/agility/willpower 各 +8 | 8h×0.85^成癮,夾 MIN 1h |
| 月糖亢奮(弱) | 屬性 | speed/agility 各 +5(無 willpower) | 4h×0.85^成癮,夾 1h |
| 斯庫瑪回復 | 續航(一次性) | fatigue +80、health +30 | 月糖僅 fatigue +40 |
| 戒斷負屬性▼ | 屬性[負] | str/willpower/agility/endurance 各 −3×step(step1–6,最深 −18) | ★唯一**減** str 的層(懲罰方向,不破紅線) |
| 戒斷負技能▼ | 技能[負] | alchemy −3×step(−3→−18) | 亢奮時清空;只削煉金 |

> 每次用藥 addiction +1(夾 10);成癮≥3 清醒起戒斷;清醒滿 2 日 addiction −1。亢奮 attr 與戒斷 attr 共欄互斥。

### 達貢之力(★四層中唯一純永久、無動態/無懲罰;md7 結局 grant)
| 子層 | kind | 數值 | 備註 |
|---|---|---|---|
| `dagon_attr_bonus` | 屬性 | str +18、willpower +12、endurance +12(合計 +42) | 🔴str +18 放近戰基礎傷(非偷襲倍率);校準介於吸血 T3 與狼人 T4 |
| `dagon_skill_bonus` | 技能 | destruction +10、conjuration +8 | 助毀滅/咒術;不碰 sneak |
| `dagon_resist` | 抗性 | fire +60 | ★可抵銷吸血 T3 火弱點(−30→淨 +30,全層相加非取最) |
| `dagon_magic_bonus` | 資源上限 | magicka +25(直接加 max_magicka) | 獨立於 intelligence 衍生 |

### 死靈師永久升級(R106C;靈魂 token 買斷·`char.necro_upgrades`·**每種費用皆漸增曲線**·解鎖走 conjuration 25 里程碑 has_soul_economy·取代省魔)
| 子層 | kind | 數值 | 費用曲線 | 備註 |
|---|---|---|---|---|
| 亡者生命 undead_health | 真·亡者 max HP | +6/級·夾 NECRO_HEALTH_CAP=**30**(平坦) | [10,20,40,80,160] | magic.cast 召/復生真·亡者時平坦加值(疊亡者統御後);base 骷髏 32 HP → 極致 62 |
| 亡者護甲 undead_armor | 減傷(護甲值) | +2/級·夾 NECRO_ARMOR_CAP=**10** | [10,20,40,80,160] | ★**唯一走 combat._armor_rating 而非 attr()** 的永久獨立層(同 passive_armor 相加·絕不寫 base·非資源不 recompute);offense-neutral |
| 亡者軍團 undead_cap | 軍團上限 | 同場真·亡者上限 +1/級(base 3·max +2→5) | [100,**500**] | **破牆主槓桿**(base 3 守 dagon 0%·擴到 5 極致 40% 破);magic.cast 讀 undead_field_cap |
| 喚魂精算 grave_thrift | token 折減 | 真·亡者召喚 token −1/級(**可降至 0**·max 2) | [100,300] | 讀 necromancy.spend_cost(raise_thrall 3→1 仍≥1·復生1/奴役2 可免費) |

**真·亡者分軸縮放**(非升級·使用者拍板 技能→生命·法術威力→攻擊):
- **生命** `necromancy.undead_conj_scale`:乘 `FLOOR 0.4 → 封頂 1.25`(線性隨 **base_skill(conjuration)**/100·初始更弱)。
- **攻擊** `necromancy.undead_attack_scale`:乘 `智力威力 × (法袍套裝 + 法杖焦點 + 誓福威力)`·**刻意不含 conjuration 技能**·夾 `UNDEAD_ATK_SCALE_CAP=2.0`(布衣 int100 ≈1.30·大法師袍 ≈1.49)。
- 再疊亡者統御(HP+30%/傷+20%)+ 亡者生命平坦加值。**極致投入(滿升級+滿法師裝+conj100)可 ~67% 磨穿終王牆 = 極致付出的真實回報**(R63·使用者拍板);base/新手仍守 ~0%。

---

## ② 裝備層(附魔/套裝/淬鍊/神器)

### 附魔(soul=魂等級、mysticism=祕法技能;mag×(1+enchant_potency),potency 來自里程碑「靈魂虹吸」預設0)
| 附魔 | kind | factor / 公式(例:soul4·myst50→myst100) | 載體 | 疊加 |
|---|---|---|---|---|
| fortify_skill | 技能 | 飾品×2.0→8→12;護甲×1.5→6→9 | enchj/encha | 聚合相加→skills;餵 char.skill() 不回門檻(R21) |
| fortify_attribute | 屬性 | ★僅飾品×1.2→5→7 | enchj | 聚合相加;護甲刻意排除 attr |
| fortify_resource | 資源上限 | 飾品×3.0→12→18;護甲版 armor_fortify→13→19 | enchj/encha | 護甲版額外經 armor_fortify_totals 餵 recompute;進有效上限(R05) |
| resist_element | 抗性 | **R66 soul^0.7 非線性**·大魂飾 單元素~18/魔抗~9(護甲 12/6)·**魔抗=單元素÷2**(每點覆蓋火/霜/電);myst75 ×0.83·myst50 ×0.67·+potency ×1.2 | enchj/encha | 附魔聚合相加(equip_resist);**R131 最終元素傷害=元素層×魔抗層〔`(1−元素抗/100)×(1−magic/100)`·相乘不相加→疊過100不再歸零〕**;**單層**100%=完全免疫,負值=弱點放大(最高2×) |
| resist **physical**(R127) | 抗性 | 護甲之外的乘性物理減傷·**pen 完全無法穿透**(抗性層非護甲層)。走**魔抗低階不 ×2**(物理已有護甲·保守):大魂 甲6/飾9;藥 brew(troll_fat/bear_claw/bone_meal)~16;誓福 sundered_arcanist 10 | enchj/encha·潛時藥·boon | 聚合相加,但**玩家側夾 `PLAYER_PHYSICAL_RESIST_CAP=25`**(守 R71 群戰風險;boss〔真身 60〕不夾);**玩家被物理命中的下限**:乘在護甲之後的各層(物抗 / 壁壘 / 盾牆 / 重盾 / 聖化領域 / 格擋姿態)疊到「大於 0 卻四捨五入成 0」時補成 1 點(2026-12-11;元素 / 怪被打 / 恰為 0 不補) |
| weapon_element | 傷害 | ×3.0→13→19;fire/frost/shock | enchw | 🔴**無視物理護甲**、吃元素抗;加在最後、不被偷襲倍率放大 |
| weapon vampiric | 續航回復 | ★傷害×0.30 回血(雙持 0.48);**enchant.magnitude(%)可覆寫**(悲傷之刃 50);命中必觸發 | enchws | 主+副(×0.6)累計一次回血;夾本擊 dmg 內;**無血肉之軀(bestiary `bloodless`:白骨 / 幽魂 / 構造 / 元素 / 魔神 / 植物 / 不死〔含吸血鬼〕)吸不到**(2026-12-11),戰報「沒有血肉,兵刃汲不到血」 |
| weapon paralyze | 控場(★充能) | proc 10%、turns=1;**mag=充能容量**=round(soul×5×(0.6+myst/100))→ soul4·myst50≈22 | enchws | 🔴**solo boss 高機率抵抗**(R44·原 R15 免疫);觸發扣一格、歸零不觸發;舊式 mag=0=legacy 無限 |
| weapon regen | 續航回復 | ×1.5→7、turns=3 HoT(副手×0.6) | enchws | source 去重(主手優先,命中刷新不疊) |
| weapon DoT(burn/chill/jolt) | 持續傷+異常 | 每回合×1.2→5→8(fire/frost/shock);turns=3、吃元素抗;rider:chill→weaken15%·2t、jolt→扣魔8+stagger20% | enchws | 掛 dot 經 tick_effects;命中刷新取 max(免疊爆);與 enchw 即時並存 |
| weapon absorb(health/magicka/fatigue) | 吸取續航 | 命中回攻擊者×1.5→7→10;absorb_health 另扣目標(**solo boss ×0.5 夾**) | enchws | 玩家專屬;夾資源上限;health 杜絕無限回血泵;**absorb_health 打無血肉之軀:不扣牠也不回我**(2026-12-11;吸取法力 / 體力不受影響) |
| weapon soul_trap | 集魂(★充能) | 命中掛 soul_trap(turns3);**mag=充能容量**(同 paralyze 公式) | enchws | 已擒不重複;歸零不觸發;src=weapon(人形/黑魂專屬法術)；發魂走填充循環 |
| weapon berserk | 傷害 | ★依攻方**已損生命**比例提傷,封頂 magnitude%(維蘇拉德 30);**滿血=×1**(開場偷襲不放大) | enchw(berserk) | 整擊物理傷害相乘(滿血 ×1.0);全遊戲唯一會連偷襲倍率一起放大的加傷 |

> **充能型(soul_trap/paralyze)**:魂石等級=電池容量(編碼進 id mag 欄);現存充能在 `char.enchant_charges{item_id:int}`(存檔欄),`action_recharge_enchant` 以魂石回充(+soul×5,夾容量)。其餘武器效果無充能(魂石已決定威力)。
> **靈魂石階**:微1/次2/普3/上4/**大5**(danger5);**黑魂石**(soul5)囚人形/有靈魂(需空黑魂石+法術擒魂,+infamy)。擒魂填手上**空魂石**(夠裝最小階),無則逸散。
> 餵 char.skill()/char.attr() 而非 base → 絕不回饋成長門檻;改 equipped 後必 recompute_max_resources(帶 gamedata)。

### 護甲套裝(穿滿同材質 4 件 helmet/cuirass/gauntlets/boots,盾不計;★一次性整套,聚合進對應 dict)
| 套裝 | kind | 數值 |
|---|---|---|
| 皮革 leather | 技能 | sneak +15 |
| 玻璃 glass | 技能 | acrobatics +15 |
| 矮人 dwarven | 屬性 | ★唯一給屬性的套裝:endurance +10 |
| 鐵 iron / 鋼 steel | 資源上限 | health +15 / +25 |
| 精靈 elven | 資源上限 | magicka +30 |
| 魔族 daedric | 資源上限 | ★最高生命套:health +60 |
| 龍祭司 dragonpriest | 資源上限 | ★最高魔力套:magicka +110 |
| 黑檀 ebony | 抗性 | magic +15%(通用,同削 fire/frost/shock) |
| 龍鱗 dragonscale | 抗性 | fire +25% |
| 學徒布袍 cloth | 資源上限+施法折扣 | magicka +40;★cast_fatigue_factor=0.80 |
| 大法師 archmage | 資源上限+施法折扣 | magicka +70;cast_fatigue_factor=0.65 |

### 淬鍊(★獨立永久層,綁 item_id,永久不衰減;僅玩家;改 combat/formulas 必跑 sim R25)
| 淬鍊 | kind | 數值 | 上限 |
|---|---|---|---|
| 武器淬鍊 | 傷害 | +2 傷/級,滿 +10 | min(5, smithing//20) + 里程碑「淬火宗師」+1 |
| 護甲淬鍊 | 減傷(護甲值) | +1 護甲/級/件,穿戴件加總 | 同上;卸下不計 |

### 神器(固定資料附魔,單件不觸發套裝)
| 神器 | kind | 數值 |
|---|---|---|
| 十字軍護心 crusaders_aegis | 抗性+護甲 | resist fire +50%、armor 32(heavy cuirass);配 magic 抗逼近免疫 |
| 黎明之牙 dawnfang | 傷害 | weapon_element fire +28(★全遊戲最高之一,無視護甲);本體 dmg24 sword |
| 魔銳茲之刃 mehrunes_razor | 傷害 | weapon_element shock +25;dmg16 dagger speed1.5(偷襲流主力,可雙持) |
| 魔典·哲思之卷 mysterium_xarxes | 技能 | conjuration +15(amulet) |
| 焚天劍 skyburner | 傷害 | weapon_element fire +26;dmg23 sword(龍喉巢穴專屬,單一來源不可刷) |
| 百戰勳刃 valor_blade | 傷害+續航 | regen 3×3 HoT;dmg22 sword(★戰士公會掌門) |
| 馬格努斯之杖 staff_of_magnus | 傷害 | weapon_element shock +26;dmg11 staff(★法師公會掌門) |
| 骷髏鑰匙 skeleton_key | 技能+效用 | security +20 + 撬鎖必成/不耗開鎖器(amulet;★**Nocturnal 暮光聖陵**神器,竊鑰分支;R47 換手自盜賊公會) |
| 灰狐面具 gray_fox_mask | 效用(R47) | `talk_down_cap`:衛兵說退**賞金上限 +120**(120→240,疊 silver_pardon 320)+ 成功率下限 0.25(helmet;★**盜賊公會掌門**·提高可協商罰金) |
| 悲傷之刃 blade_of_woe | 續航 | vampiric 吸血 50%;dmg16 dagger(★黑暗兄弟會掌門) |
| 十字軍聖壁 crusaders_ward | 抗性 | resist magic +30%;armor 24(R41 轉雙手重盾;★九神騎士團掌門;R142 更名與 R108 聖物 crusader_shield「十字軍聖盾」區隔) |
| 維蘇拉德 wuuthrad | 傷害 | berserk 最高 +30%(依已損生命);dmg23 war_axe(★戰友團掌門) |
| 瓦巴賈克 wabbajack | 混沌(R46) | weapon_status `"wabbajack"`:命中**隨機六效果**〔元素爆發對首領 ×0.5 / 隨機控場走 `apply_control` / 回自身資源 / weaken0.20 / 回火自傷 max(1) / 回火治敵〕·回火 16% 自平衡(永不嚴格最優)·**玩家不可鍛造**·dmg10 staff(★瘋神謝歐格拉斯神器) |
| 秩序之劍 sword_of_jyggalag | 秩序(R48) | enchant `order`:**移除傷害變異**(傷害 roll 永遠取最大 `DAMAGE_ROLL_HI`=1.15·≈平均 +15% + 零隨機)·**反 Wabbajack**·always-max;sword 沒有偷襲專精加成(×1.0)·dmg26 1H sword(★秩序之主賈格拉格神器) |

---

## ③ 里程碑 perk(已選 chosen_fortify_options;絕不寫回 base,只認 base_skill 判門檻 R21)

### 永久 fortify 層(stats.recompute_mastery_bonuses,在 recompute_max_resources 內先跑;聚合相加)
| 層 | kind | 代表數值 |
|---|---|---|
| skill_fortify | 技能 | +6~+10(*_75多+8、*_100 +10) |
| attr_fortify | 屬性 | +4~+6(*_100如 iron_body str+5、tireless speed+6) |
| resist_fortify | 抗性 | magic +10~+15、disease +25~+30 |
| passive_armor | 減傷 | 多源相加 4~30(石膚30〔R215:20→30,與瞬發護體對位·被動常駐 vs 節奏〕、銅皮鐵骨18…〔R193:鐵布衫 12 已改體力化傷,見 fatigue_ward 列〕;總減傷夾 85% 硬頂+遞減,不趨近免疫)〔R118:變化魔皮14→shield_recoil·R120:靈光護壁 spectral_aegis→arcane_erosion 秘蝕(破抗 debuff·非護甲)〕 |

### 偷襲/刺客鏈(🔴詳見第④紅線小節)
| perk | kind | 數值 | 疊加 |
|---|---|---|---|
| 影刃·割喉 shadowblade(R242 取代舊「偷襲倍率 ×1.2」) | 主動戰技 | `mastery.throat_cut`:hp_frac 0.6、fatigue 20(乘超重);窗口 = 偷襲後的下一個行動(踉蹌餘韻 + 匕首流血);非首領且血量 ≤ 60% → 處決(零 rng、無視護甲物抗)、solo 首領 → 再施踉蹌 + 流血(不處決、無直接傷害) | 🔴**不再乘進 sneak_mult 鏈**(偷襲傷害與未選逐位元組同);弓的偷襲沒有流血 → 弓手用不了 |
| 踏影·潛伏 shadowstep(R242 取代舊「隱遁成功率保底 0.15」) | 戰鬥內狀態 `lurk` | 隱遁成功後進入;安靜動作(喝藥 / 塗毒 / 自身·友方目標且有戰鬥效果的法術〔`combat.LURK_QUIET_SPELL_KINDS` 白名單;羽落 / 念力 / 隱形 / 驅散 / 淨疫與失敗的施法算現身〕)每次付 upkeep 8 體(乘超重;付不起 → 潛伏結束且不扣剩餘體力)並在**同伴階段之前**擲維持檢定(預覽 = 實擲) = `restealth_chance`(used = 已潛伏回合、不吃連環踏影 / 翻滾;≥4 敵 ≈ 5%);維持 → 敵人命中你 −0.30(`LURK_HIT_PENALTY`,夾 0.05)、有友方時敵人打你的機率 0.55→0.15(`LURK_PLAYER_AGGRO`);失守 → 先機消失 + 該輪敵人攻擊視為突襲(overextended:閃避 / 格擋不計) | 🔴首領存活時進不去(`lurk_can_enter`);戰鬥內常駐(`BATTLE_LOCAL_KINDS`,離戰整包清);無「純等待」動作 |
| 致命烙印 deathmark | 破甲+耗體 | pen +0.35、fatigue15、turns4、cd6 | 🔴僅 follow-up(`not sneaking` 閘);最終 pen 夾0.85 |
| approach_bonus | 偷襲機率 | 各 0.10/0.10/0.12(相加最高0.22) | 只動搶開場頻率,夾[0.05,0.97] |
| 武器流派 weapon_mod | 傷害/命中/破甲 | power(偷襲前套)blade0.08(R191:刀劍 100 savage +0.12 已改主動戰技搏命連斬)、鈍器0.10(100 階已改主動戰技:橫掃 / 蓄力重擊〔R245〕,不再加 pen、不再附 weaken)、徒手0.15(R103:25 節點 fist_basics +0.05 已移除→改授 offbalance_unlock;R193:徒手 100 transcend_fist +0.10 已改主動戰技崩勁釋放,見失衡 ramp 列);hit/pen/recoil/fatigue/poise_stacks(擒拿手每擊 +1 層〔R240;原 poise_rate 0.6 倍率〕)/on_hit | 🔴power 偷襲倍率**之前**算但不吃倍率;同 target 相加、on_hit 取最後;poise_stacks 僅 hand_to_hand 命中時讀 |
| 徒手失衡 ramp offbalance | 徒手傷害遞增(敵側暫態·鏡像 conduct R75) | 每層 +4%·夾 OFFBALANCE_MAX_STACKS=8(+32%);徒手命中固定 +1 層(擒拿手 poise_stacks +1·不隨技能〔R240;R240 前為 +1+skill//50 層×(1+poise_rate)〕)·窗口 3 回合·**不入存檔 R03** | 🔴只玩家徒手(`wpn_skill_id=="hand_to_hand"·not beast`)讀寫·ramp 閘 `not sneaking`(不放大偷襲);門檻4踉蹌·滿頂8 機率0.25 真擊倒(走 apply_control·solo 機率抵抗)+重置;**R103 gated:須 hand_to_hand≥25 解鎖(offbalance_unlock 自動授予)且未穿重甲(`inventory.wears_heavy_armor`)→ 重甲/未解鎖完全不累積**·R193 崩勁釋放(徒手 100 主動戰技):失衡≥4 層 → 釋放全部層數一記 ×(1+0.20×層)·耗 20 體+一揮·sneak=False·不再累積新層;命中依釋放前層數踉蹌(≥4),滿 8 層時 25% 改為擊倒(擊倒不另踉蹌;solo 王抵抗時該擊無控場,沿襲普攻路徑;R239 取代 R193「釋放不踉蹌/不擊倒」)·命中清層落空保留 |
| 徒手成長 unarmed_growth | 徒手基礎傷害 | `formulas.unarmed_growth`:徒手技能 ×0.08(每 12.5 點 +1,技能 100 = +8,封頂 100);`combat.fist_damage` 單一出處,角色卡同一個數字;獸爪 / 束縛兵刃 / 重盾盾擊不走(R248) | — |
| fatigue_ward(R193 鐵布衫) | 減傷(體力代扣) | share 0.20(物理傷害的 20% 由體力 1:1 代扣,體力見底即停) | 🔴最終扣血前、所有減傷之後才化傷(不繞過任何夾限);只物理(含遠程物理),元素/法術/DoT/反傷不吃·獸形無效;零 rng·未選 share=0 不動;替換舊 passive_armor +12(不兼帶) |
| 秘蝕 erosion(破抗)| 削目標通用魔抗(敵側暫態·鏡像 conduct R75·削抗非增傷) | 每層 −EROSION_RESIST_PER_STACK=3 點 magic 抗·夾 EROSION_MAX_STACKS=5(−15)·**R121 湮識命中該敵 → 升 EROSION_DEEP_MAX_STACKS=10(−30·本場單敵·`_deep_erosion` 暫態旗標)**·floored≥0(只蝕既有抗性不製造弱點);傷害法術命中 +1 層·窗口 EROSION_TURNS=3·**不入存檔 R03** | 🔴僅 `mastery.has_arcane_erosion`(mysticism_100 秘蝕頂點)持有者的**任何傷害法術**施加+受益;因火/冰/雷亦吃 magic 抗 → **輔助所有傷害魔法**(非僅秘術 magic 系);`{**resist}` 複製不 mutate boss·非頂點者短路→sim byte-identical;達貢 fire85 恆牆·−15/−30 削抗不破 800 offense 牆(sim 全 0-1%) |
| 念力球反噬 _dungeon_curse(R121)| 隨機大減一項**非秘術**技能(玩家側暫態·地城限) | −_ORB_CURSE=40(夾≥0·優先有點數技能·不重複);`orbs:true` 地城每層一顆念力球·念力術破之免患·未破離層/決戰即反噬·**不入存檔·離場即清+進場重置** | 🔴 skill() 讀暫態負層(None→+0 byte-identical);念力術破球免患·靈視/靈識揭球位置;唯秘術試煉 soul_sanctum 有;唯一呼叫端清防滲出 |
| armor_sneak_relief | 潛行 | relief 1.0(全免護甲噪音懲罰) | 單源;不放大倍率 |

### 法師/施法(🔴改施法常數 R10/R14 須跑 sim)
| perk | kind | 數值 |
|---|---|---|
| 過載/各省魔/凝練 spell_mod+overload | 傷害/續航/護盾 | power+:destruction0.20/alteration0.10〔R215:75 術法增幅 0.15 與 100 術法精純 0.15 已退場,只剩 50 術法凝練〕/restoration0.10〔holy_zeal·R122;R249 起 100 階不再是威力加成〕/mysticism0.10+0.15(相加,吃 _power → 傷害·護盾·結界·聖光);cost:0.92/0.85/過載1.30(相乘);impact stagger0.35 |
| 聖騎士反死靈 smite/radiant(R123·恢復) | 傷害/專精 | **治療傷害不死**:minor_heal/heal/close_wounds〔smite_undead〕指向不死敵造傷=回復量×`HEAL_SMITE_FACTOR`=0.5×威力(element magic·吃 magic 抗);**對活物零傷害**(恢復系對活人零遠程輸出→靠近戰)。驅散亡者(turn_undead·holy 控場只對不死)。終極 **破曉之光**(radiant·治全隊 heal55×威力 + 灼燒全體不死 mag38×威力·經聖光試煉取得) |
| 聖化領域 consecration(R122·恢復) | 減傷守護 | 自身限時光環·來襲傷害(物理+元素)×(1−mag)·mag 0.20(+聖化壁壘 sacred_bulwark 0.10=0.30)·turns3·gated 玩家·刷新非疊加 |
| 奧術連鎖 cascade | 傷害/續航 | power+8%/層、省體×(1−0.12/層,夾≥0.4)、max_depth2(最高+16%/省24%);停手即散 |
| 共鳴一擊 resonance | 傷害 | 🔴transfer0.5(下一近戰灌半數法力作元素傷)+dot4×3;加在最後、不被偷襲倍率放大 |
| 法力回擊 mana_on_hit | 資源回復 | 近戰命中 +4 魔力 |
| 雙重/束縛召喚 summon_mod | 召喚 | twin:extra1隻×0.6血;bound_blade:hp+0.25/turn+1;**R203b 永契之僕**(`lasting_summon`)改 `anchor:1`(取代舊 +1 回合),見下列 |
| 永契之僕 anchor(R203b·召喚 100) | 召喚物續存 | 場上無存活契僕時,下一隻**非亡者、非支援型**(bestiary 有 `spells` 者如治療精靈除外)召喚物成為契僕(暫態 `_anchor`·不入檔):`combat.tick_summons` 不遞減回合 → 戰鬥每輪 / 地城每走一格都不逾時;同時一隻·計入非亡者同場名額 `SUMMON_FIELD_CAP`=3;預覽 = 實擲共用 `magic.summon_outcome`;**地城跨戰**:`run_battle` 戰後把戰鬥中召出且存活的契僕寫回 `carry_allies`(身分比對),野外戰鬥照舊隨戰鬥結束消散 |
| 束縛兵刃 bound_weapon(R106 / R204·召喚學派) | 近戰武器取代 | 凝出法系近戰武器**完全取代**裝備武器(`combat._swing_context` bound):固定基礎傷害(劍 14 / 釘錘 14 / 戰斧 17 / 巨劍 20)× `(0.5+召喚/100)×(0.75+力量/160)`,元素 magic〔無視護甲與物抗,只吃魔抗單層〕,不吃法術威力 / 淬鍊 / 附魔 / 塗毒;持續 6 回合(長劍 8 回合;R205 起不吃任何里程碑加成,原「束縛精通」已由召喚 50「戰陣號令」取代);**會吃偷襲倍率**(使用者 2026-11-22 拍板維持;對首領受「首領戒心」折扣(R247),`test_r204_bound` 掃全部 solo 首領守住)。**R204 握法**:巨劍 / 戰斧為雙手形(`two_handed`),不能與任何盾同持;雙手重盾下任何束縛兵刃凝不出(`magic.bound_conflict` 單一出處:`cast` 退魔退體 + 選單標「需先卸下盾牌」/ 戰鬥與備戰選單不列);`inventory.armor_equip_block` 擋戰外殘留效果下裝盾。**揮擊耗體**以束縛自身速度計(spell effect `speed`:巨劍 0.8 / 戰斧 0.85 / 長劍 1.2〔輕快耐久:持續 8 回合〕,釘錘預設 1.0〔擊晕控場〕),不讀休眠中的裝備武器;**反擊**(盾牌完美格擋 / 輕甲閃身反打)與一般揮擊同屬元素(`combat._counter_resist_kind`);偵查備戰可預凝。對的構築:獸人 / 戰士座 + 力量 100 / 重甲 100 + 恢復 50 + 8 瓶藥水(`sim_builds` `bound_knight` 雙手 / `bound_knight_1h` 單手 + 盾 + 姿態)—— 對 6 魔人 / 5 巨魔 / 古龍 / 烏瑪利 ≈ 100%,達貢 ≤ 1%;法袍法師版(力量 30)刃傷只有騎士的 ~2/3 且 HP 140 → 0~13% |
| 瞬發契印 quick_seal(R203c·召喚 75 conj_efficiency) | 行動經濟(免費·有限) | 每場第一道**召喚系**(conjuration 學派:召喚/復生/亡者/束縛)法術選單階段當場施放、不耗回合並重新提示;成功才記帳(戰內 `quick_seal_spent`·PERSISTENT_TURNS·`BATTLE_LOCAL_KINDS` 入戰/離戰必清·HUD 隱藏,卡片標籤「瞬發契印 可用/已用」);非亡者召喚物**被擊殺**(逾時/亡者/同伴不算)→ 契印回補·最多存 1 次;失敗施法不耗契印不耗回合(安全閥 3 次);兼帶召喚術省魔 ×0.85 |
| 瞬發護體 quick_ward(R215·變化 75 quick_ward,取代術法增幅) | 行動經濟(免費·有限) | 每場第一道**自我護盾**(`combat.is_self_shield_spell`:alteration + shield + target self = 橡木膚/石膚/鐵膚;庇護術〔同伴〕不算)選單階段當場施放、不耗回合並重新提示;成功才記帳(戰內 `quick_ward_spent`·PERSISTENT_TURNS·`BATTLE_LOCAL_KINDS` 入戰/離戰必清·HUD 隱藏,卡片標籤「瞬發護體 可用/已用」);🔴**一場一次、不回補**(護盾不陣亡,與契印的召喚物陣亡回補刻意不同);護盾單槽(R211)→ 免費那道只取代舊盾;失敗施法不耗記帳也不耗回合;與契印記帳獨立(資格互斥:召喚系 / 護盾)。短戰鬥最划算(穩態模型估算:戰鬥 4–6 回合約少受 25–29% 物理傷,約 10 回合持平,更長則被石膚 +30 追過) |
| 就地起屍 auto_raise(R203d·召喚 75 soul_harvest) | 召喚(免費·有限) | 每場第一具符合資格(`magic.reanimate_candidate`:非 solo/已復生/BOSS 爪牙)的敵屍,回合末、召喚物計時之前自動起屍為真·亡者(參數取亡者奴役:滿血·回合 6+1);**不收法力/體力/token**;戰場須仍有存活敵人·亡者軍團未滿(滿了不耗掉那一次)·一場一次;兼帶每擊殺 +1 靈魂 token(`soul_harvest_bonus`)。**屍僕(使用者 2026-11-22 拍板)**:起出的亡者成為屍僕 `_servant` —— 不遞減回合(`combat.is_persistent_servant`,與契僕共用不逾時 / HUD「永駐」/ 地城戰後寫回邏輯)、直到被擊殺;同時一具、**獨立於契僕名額**(可與永契之僕並存)、仍計入亡者軍團上限;已有屍僕時起出的是普通限時亡者;所有自動起屍亡者標 `_free_raised` → 存活不回收 token(免費產物不退款,否則不逾時屍僕每場白送 1 token) |
| 戰地搶救 triage | 資源折扣 | 同伴<30%時下道治療 魔×0.15/體×0.25 |
| 靈魂虹吸 enchant_potency | 增幅 | 🔴附魔強度×1.2(製作乘子,R15) |
| 濃縮/萬靈藥 potion_potency | 增幅 | 藥水/毒效 ×1.20~1.35(濃縮0.20+萬靈藥0.15 相加;只放大 DoT/buff/回復,不碰控制毒) |

### 防禦/續航/控場
| perk | kind | 數值 |
|---|---|---|
| 壁壘 bulwark | 減傷+代價 | 受物理×0.85、攻擊耗體×1.20(真權衡;僅物理,元素穿透) |
| 不屈祝禱 steadfast | 續航回復 | 血<25%→regen4×3(共12) |
| 溢盾 overheal_ward | 減傷 | 溢治60%轉盾、cap=生命×0.5、turns4(R21夾cap) |
| 反傷流(R42:armor_reflect / block_reflect / **thorns 荊棘附魔**) | 反傷 | 受物理近戰擊中 → 反彈**「攻方完整物理輸出(連格擋前)= raw/block_factor」**(★R42 解耦護甲/盾牆/重盾/格擋,龜也反得動)× 比例:重甲反震 0.06(被動)+ 盾反 0.10(耗體 10·力竭不計)+ 荊棘附魔(盔/胸/手/靴/盾·1%/靈魂階·max 25%)→ max **0.41 of raw**。物理限定(元素穿透不反=反傷流剋星)、player-only(無環)、**不夾**(物理敵 raw 上限小 → 永不一擊反殺) |
| 格擋姿態/重盾掩體(R137/R138·戰鬥 stance·`guard_stance` active_effect 不入檔) | 姿態 | 立/收各耗一回合;姿態中攻擊 ×`GUARD_STANCE_DAMAGE_TAX 0.75`(damage_factor 車道)、來襲卸力 `0.38×block/100`+斯丹達爾之佑 0.10(物理全額·元素折半·總夾 0.60)、被**物理**命中觸發 block 反擊樹(反擊傷套物抗)+ block XP;**R138/R138b 持雙手重盾**:元素卸力係數 0.5→**0.70**(乘在姿態卸力上·block100 → 物理卸 38%/元素卸 ~26.6%·**元素恆 ≤ 物理**〔使用者鐵令「格擋不可能防元素比物理多」〕)+ **掩體回氣** +2 體力/回(🔴 <攻擊成本 ~4.2 → 邊打邊回不可能;力竭也回=脫困非永動);`fatigue>0` 閘整組(回氣除外);**R220 姿態鎖施法**:持**雙手重盾**且立著姿態 → 雙手占滿,**一切法術施不出**(`combat.casting_locked`·`magic.cast` 閘在任何扣費前擋下;戰鬥選單「施法」標「鎖定」、↻ 再施不提供;要施法須先收起姿態〔耗一回合〕;🔴 只鎖重盾姿態·輕盾姿態 / 無姿態 / 獸形不受影響·**不依 fatigue>0 閘**);量測依據見 handoff R219「R138 龜殼施法者量測紀錄」 |
| 調息(R147·運動·主動戰鬥動作·非增益層) | 動作 | 戰鬥選單「😮‍💨 調息(耗一回合)」·體力未滿時提供:回體 = `rest_fatigue_amount(運動)`〔base 8+技能×0.15·非運動者僅 8〕+ 里程碑 `rest_bonus`〔開源 25/75 = 8/12 SUM·max +20;R194:100 階二次呼吸改機制,不再 +16〕;**🔴 自動解除格擋姿態/盾牆**(恢復⇔持姿態互斥→防無限姿態)·耗一回合=不攻擊(零輸出=唯一成本閘)。運動樹二選一:開源(調息回更多)vs 節流(`fatigue_cost_bonus` 省體·50/75 兩節點 SUM 0.10+0.12·夾 0.35;R194:100 階無盡之軀改機制,不再 −0.12·少需調息) |
| 一氣呵成 second_breath(R194·運動 100 二次呼吸) | 續航(免費·有限) | 行動時體力 ≤ 25% 最大體力(`below`·mastery.json)→ 免耗回合回復一次調息量(`rest_fatigue_amount` + `rest_bonus`,夾 max) —— 🔴 R147「恢復必須付代價」的**有限例外**(使用者 2026-11-21 拍板):一場一次(戰內記帳 `second_breath_spent`·PERSISTENT_TURNS·入戰/離戰/preserve_buffs 必清·HUD 隱藏)·不碰力竭懸崖(回氣在已歸零之後)·零 rng·未選不動 · R197:戰鬥卡片我方標籤顯示「二次呼吸 可用 / 已用」(與觸發共用本場已用記帳) |
| 殺勢回體 fatigue_on_kill(R194·運動 100 無盡之軀) | 續航(免費·有限) | 親手擊殺(玩家武器攻擊 `resolve_attack`·活→死轉移)回 3% 最大體力(夾 max) —— 召喚爪牙(`summoned`·R134/R187 先例)不算;法術/同伴擊殺不走該 hook 不算;**效果對係數敏感**(n=300 單手劍終局抵達 boss:2% +22pp、3% +30pp、5% +38pp)→ 改 pct/below 必跑 `sim_dungeon.py` |
| 重壓 armor_stagger | 防守控場 | 受近戰物理擊中 22% 震開攻擊者(stagger turns:2 → 撐過回合末 tick,對敵下次出手生效) |
| 石膚反擊 shield_recoil(變化 100·R118) | 防守控場 | **作用中護膚盾**(`magic.active_shield>0`·橡木/石/鐵膚)時受近戰物理擊中 30% 震開攻方(stagger·`apply_control` 非遞迴);把被動 flesh 接上主動反噬。搭負重(敵 −20% 命中·見法術)=「物理操縱防禦控者」 |
| 元素護膚 shield_elemental(R215·變化 100 elemental_ward,取代術法精純) | 減傷(元素) | **作用中護盾**的 30%(`factor 0.3`)當作對**火/霜/電**的元素護甲:`formulas.shield_elemental_multiplier` = 1 − e/(e+100),e = 護盾值×0.3(後期石膚 112 → 25%、鐵膚 153 → 31%);**只算護盾本身**(不含穿戴/被動護甲)→ 一般情況小於同盾物理減傷(R138b;極重甲疊盾〔護甲 >233〕時邊際反超 <1pp、魔抗另計,見 handoff R216 A2);乘在元素抗性×魔抗**之後**(獨立第三層,`combat` 元素分支 `mult *= magic.shield_elemental_factor`);範圍=敵方直擊元素傷害(毒/疾病/魔法元素/DoT 跳傷不吃);只玩家;任何來源的護盾同一對待(R190);k 為單一常數(JSON `factor`),0.3 = 使用者 2026-11-25 拍板(評估 0.3/0.35/0.4:0.3 使龍祭司袍疊魔抗時元素總減傷 63% < 選石膚路徑的物理 65.5%)。與石膚反擊對位:持續減傷 vs 近戰物理踉蹌 |
| 雙手重盾被動減傷 great_shield mitigation(R41) | 減傷 | 裝雙手重盾(`great_shield`)→ 受物理 ×(1−mitigation)(iron→daedric 5~8%·crusaders_ward 10%);套 `_shield_wall_factor` **後**乘性疊加、僅物理、獸形不套;重盾占雙手·普攻走盾擊(`bash_damage`·練 block) |
| 生生不息 regen_mend(R249·恢復 100 `wound_mend`,取代每回合自癒 8) | 續航 | 自己施放的生機 / 生機共鳴在身上時,每次被打中當場癒合 = 每回合回復量 × 0.5(約 8~10),不超過這一下的傷害;死者不癒合;同伴施放的不帶 |
| 聖療·振作 heal_rally(R249·恢復 100 `rally_heal`,取代治療 +20%) | 攻勢 | 戰鬥中單體治療一次補回受術者 ≥ 25% 血量上限 → 被補的人立刻一次基本攻擊(自己照付體力、吃姿態稅、不吃偷襲);不限次 |
| (減益)達貢灼傷 sear(R250) | 治療打折 | 被達貢 / 真身打中 → 接下來兩次行動,受到的治療法術 ×0.5(直接治療 / 破曉之光 / 同伴施的 / 生機 / 當場癒合);藥水、吸血不受影響;刷新不疊、驅散可解 |
| 身輕如燕 evasion_bonus | 命中(扣敵命中) | 多源相加 0.02~0.05(含幻影步 afterimage +0.06、借風騰挪 misdirect +0.06、臨陣預判 alert_prep +0.04 這三個選項兼帶的平調閃避,同源聚合),★硬夾 EVASION_BONUS_CAP=0.15 |
| 殘影層 afterimage(R186·輕甲 100「身如鬼魅」phantom_step·戰鬥內 `afterimage` active_effect 不入檔;兼帶舊 +0.06 平調閃避〔選項的 `evasion_bonus` 欄,由 `mastery.evasion_bonus` 同源聚合、夾 EVASION_BONUS_CAP;雜技閃避線構築仍被 cap 擋成 0,上限不碰〕) | 戰技蓄勢 | 閃過**任何**敵攻(含元素/遠程;與 R145 閃身反打限物理近戰不同)+1 層(上限 3)、被命中受傷 −1 層(歸零即移除);≥2 層可選「殘影連襲」:耗盡殘影,每層連擊**當下最低血**敵一記(每擊 = 普通攻擊傷害〔`strike_factor` 1.0·damage_factor 車道;每擊各結算附魔/副手〕·武器不限·🔴 `sneak_attack=False` 永不吃偷襲倍率·疊 R137 姿態攻擊稅),整個動作只耗**一次**攻擊體力;**第一擊之外的每記殘影擊耗 1 點氣勢**(R187 解法二,見下列);`min_foes` 預設 1(solo 也可用,資料欄可調);輕甲樹 perk → 穿重甲不生效(R141);入戰/離戰/preserve_buffs 皆清 |
| 氣勢 momentum(R187 解法二·殘影連襲的燃料·戰鬥內 `momentum` active_effect 不入檔;資料在 phantom_step 的 `momentum` 欄) | 守終王牆 | 開戰 `start` 2 點(不存在=尚未動用=start,懶建立);殘影連襲第一擊免費、其餘每記殘影擊耗 1 點;**玩家親手斬殺一名敵人 +`per_kill` 3**(上限 `max` 6;**召喚爪牙〔R134 不計擊殺〕不回**,敵人殺敵人也不回);氣勢 0 → `afterimage_ready` 為 False、連襲開不了(殘影留著);效果 turns 用大數(99 哨兵會被 tick 磨過期=白白回滿);入戰 `momentum_reset`、離戰/preserve_buffs 皆清;輕甲樹 perk → 穿重甲不生效。理由:R186 殘影連襲使武僧單挑達貢真身 9%→73%(吃不到物抗牆的額外出手),守牆靠「斬獲維持勢頭」 |
| 看破 exploit(R189·刀劍 100 `precision`,opt_id 不變;兼帶舊 +5% 命中;R190 起讀取走 `combat.afflicted`) | 戰技補傷 | 刀劍打中**踉蹌**(實際狀態或其餘韻;**任何來源皆算**)的目標 → 補傷 raw×**0.20**(raw=武器基礎傷害,不含附魔與副手補刀;走 power_bonus 車道=偷襲倍率後相加(不被偷襲倍率放大);吃護甲與物抗);**只認踉蹌**(持續型控場〔衰/緩/凍麻…〕會刷出常駐加成,P1 原型實測破牆:六態全認+R=0.30 時霜凍緩附魔使 W2 達貢 +12.7pp,見 handoff R189);未選 → 不進分支、零 rng |
| 狀態餘韻 echo(R190·`magic.apply_control` 統一留;敵方側 `echo` active_effect〔of=狀態種類,turns 2〕不入檔) | 讀取一致 | 控場(踉蹌/衰弱/遲緩/凍麻/恐懼/麻痺)成功施加,**或被去重擋下而目標此刻仍處於該狀態**時,對非玩家目標另留純讀取用餘韻:任一階段施加 → 回合末 tick 後仍剩 1 → 下一回合玩家出手時讀得到、該回合末歸零;**不影響任何實際效果**(命中減益/失能/驅散皆不讀它;tick 只遞減並靜默移除);resisted 不留、玩家本人不留、不擲 rng;讀取端一律走 `combat.afflicted`;HUD:持有狀態加乘里程碑者(`mastery.exploit_reader`,由資料推導)的敵方卡片顯示「破綻·踉」(僅該狀態實際效果已消失時);同伴/召喚物身上也會留(功能上無影響,HUD 隱藏) |
| 借風騰挪 misdirect(R187·雜技 100「凌風身法」wind_step·敵方階段 roster 層;**仍兼帶舊 +0.06 平調閃避**) | 群戰 | 閃過敵攻(落空)時 `redirect_chance` 30% 讓那一擊以**同一招**再打向隨機**另一名存活敵人**(`redirect_factor` 0.7 力道;走一般命中/元素抗性結算,**on_hit 狀態不上同伴**);每次耗 `fatigue_cost` 6 體力(不足 → 不觸發);場上須另有存活敵(爪牙算);遠程/元素招亦適用;無里程碑/命中/無他敵/體力不足 → 於任何 rng 之前返回(既有構築逐位元組不變);無戰鬥內狀態 |
| 臨危備戰 alert_prep(R187·偵察 75「臨陣預判」preempt·非戰鬥增益層;**仍兼帶舊 +0.04 平調閃避**) | 備戰 | 潛近失敗或遭伏擊時,開戰前仍可備戰 `alert_prep` 1 個準備動作(`main._approach_prep` 單一出處,offer_battle/action_murder 共用);與先機在握 `prep_bonus`(只在潛近成功且未被伏擊時算)互補、不疊加;無戰鬥內狀態 |
| 盾陣/盾擊踉蹌 | 減傷/控場 | block_hit_penalty0.25;riposte stagger0.35 |
| 懾意/懾心術/懾魂 fear_on_hit | 控場 | illusion 50/75/100:命中懼意,chance 相加夾30%、turns 取最(最長3);出手觸發(每回合一次);**solo BOSS 高機率抵抗**(R44) |
| 節氣/省勁 fatigue_cost_bonus(R147·運動 50 節氣 −0.10 / 75 省勁 −0.12) | 續航 | 攻擊耗體 ×(1−合計):兩節點 SUM、夾 `FATIGUE_COST_BONUS_CAP` 0.35(資料中僅這兩個選項帶此 kind,最多 0.22·夾限碰不到);**只減攻擊**——唯一消費點 `combat.attack_fatigue_cost`,隱遁/施法耗體只吃運動基礎係數 `fatigue_cost_factor`(max(0.6, 1−運動×0.004)),不吃這兩項(格擋的 `player_block_cost` 無正式呼叫端) |
| 健步如飛 escape_bonus(R195·運動 50 `marathon`,原「長途健步」) | 脫身 | 逃跑(`combat.flee_probability`)與潛行撤退(`combat.stealth_retreat_chance`)成功率 +0.15:加在緩肩(逃跑)/夾限(撤退)**之前** → 慢手近全額、快手遞減,永不超 0.95/0.92;**依原型分流**:戰中逃跑對武僧/刺客/弓手已貼夾限(0.91–0.95)→ 無感,單手/雙手/盾反/聖騎士/法系整趟地城死亡 ≈ −5~−11pp(`sim_flee.py` 守衛:最後一搏政策·n=300);潛行撤退端低潛行者(含武僧)仍全額 +15pp、潛行 100 的刺客/弓手貼 0.92 無感(撤退不在 sim 路徑);超大群撤退被地板吞掉(6 敵 5/40/60:0.10→0.14;8 敵不變);兼帶 `travel_bonus` 0.10(舊旅速,存檔已選者不失);撤退選單本就顯示成功率 → 加成自動可見;🔴 未選逐位元組不變(formulas `bonus` 預設 0.0)·預覽=實擲(main 三處呼叫點皆傳 gamedata);與節氣(50 級對立)關係:節氣在死亡/通關上全落雜訊內 → 快手選節氣、其餘選脫身 |

### 經濟/探索/社交(非戰鬥;多源取最高或相加)
塗毒次數 poison_charge_bonus(相加最高+5)、議價 merchant_bonus(相加0.03~0.12)、補貨×1.5、撬鎖下限 0.50(取最高)、巧手不折0.50、機關下限0.30、威嚇下限0.40、必定說服(每NPC一次)、淬火宗師+1、淬鍊省料0.50、野修下限90、戰場鐵匠(每回合自修武/甲各+2)、旅速−0.10(運動 50 健步如飛兼帶 `travel_bonus`·旅行耗時係數與坐騎/星座/神性/同伴被動相加、總下限 0.5)、偵查門檻75→50/scout_floor50。

---

## ④ 戰鬥內臨時 / 法術(active_effects;★不入存檔 R03)

### 自我增益
| 效果 | kind | 數值 | 疊加 |
|---|---|---|---|
| 再生 HoT(renewal/regen_aura/ench_regen/steadfast) | 續航回復 | renewal +10×4、aura +8×4(全同伴)、steadfast 4×3 | 🔴**R212 法術回復單槽**:renewal / regen_aura 以 `source=spell_regen` 重施取代舊的(含盟友路徑;預施連放原可疊 27 層=每回合 528);ench_regen/steadfast/宗師光環各 source 去重、各一條可同掛;tick 為 flat 不乘 power |
| 變化護盾(oak/stone/iron-flesh、ward_ally) | 減傷 | round(mag×power):橡木膚 **30×4 回合(19 魔)**/石膚 **55×5(30 魔·sim 基準不可動)**/鐵膚 **75×6(35 魔)**(R213 S1');ward_ally 40×5 | ★聚合相加進 armor_rating;**只擋物理**(R215 起 變化 100「元素護膚」另算一層火/霜/電減傷,見該列);🔴**R211 法術護盾單槽**:`source=spell_shield`,重施 / 換施取代舊的(連放原可疊:橡木膚×6=278),他源 shield(聖光溢盾/戰旗/盾牆/宗師光環)不動;**R213 階層守衛**:處處「每次施放」與「每魔力效率」皆高階勝(底甲 3–400 × 威力 0.55–3.5) |
| 溢盾 overheal_ward | 減傷 | 溢治60%轉盾,夾生命×0.5,turns4 | source去重夾cap |
| 秘術結界 ward/greater/absorb | 抗性吸收池 | 40/90/70(absorb0.5回魔);turns5 可耗盡池 | 重施去重;**只吃法術類傷(火/冰/電/魔法;毒不吃,2026-12-11)** |
| 奧術灌注(flame/frost/storm_blade) | 傷害 | round(8×power)元素傷/命中;turns5 | 🔴**R211 法術附魔單槽(全元素)**:同時至多一道,新的取代舊的(含 rider;原可疊:預施 27 層=每擊 +323、×6.8,為最強真附魔的 14 倍);可與**真附魔**(附魔台,每把一個、副手×0.6)共存;加在最後、不被偷襲倍率放大;獸形/束縛不吃 |
| 共鳴一擊 resonance | 傷害 | 半數實際法傷+引燃dot;turns2 | 🔴重施去重;偷襲不放大 |
| 束縛兵刃 bound_weapon | 武器替換 | 基礎傷14(magic),不乘power;turns6 | 重施去重;取代裝備(不吃淬鍊/附魔/塗毒/副手) |
| 召喚 summon(R105 成長)| 召喚物 HP+傷害 | **scale=min(SUMMON_POWER_CAP=2.0, _power(conjuration)×(1+boon))×力竭**;HP=基礎×0.85~1.15×scale×(1+hp_bonus)·傷害 raw×`summon_power`(=scale) | 🔴R105:召喚物**隨召喚主 conjuration 技能/法術威力/智力成長**(推翻舊「不吃_power」)·初始弱靠 bestiary 基礎·CAP 防暴衝·傷害走 resolve_attack **不吃玩家偷襲**·角色定位(魔人/魔靈伴坦克·火冰雷法師玻璃大砲)+ 元素 on_hit(火 dot/冰 benumb/雷 stagger)+ 坦克嘲諷(TAUNT_AGGRO 0.6);加入 battle["allies"](R08)|
| 復生 reanimate | 召喚物 HP | 基礎×0.85~1.15×(1+boon)×(1+hp_bonus)×力竭×0.6 | 🔴**不設 summon_power**(傷害不縮放·刻意·R106 Phase C「亡者統御」里程碑才吃成長);喚敵屍為限時盟 |
| 召喚角色擴展(R106 Phase A)| 召喚物行為 | healer 施 heal_other(power 0.8)·terror on_hit fear/weaken·束縛兵刃 archetype | 支援召喚 `summoned_healer` 走 `magic.summon_support_act`(讀 bestiary spells·pool 含玩家·門檻 0.55/冷卻 2)治療全隊;控場召喚 `summoned_terror` on_hit(fear/weaken·apply_control solo/去重);**束縛兵刃 archetype 差異化**(bound active_effect `archetype`:釘錘 stagger·巨劍 mag20·斧 pen 對元素略過·甲=shield60);皆 innate·不吃玩家偷襲 |
| 凝神 restore_fatigue | 資源(瞬時) | +40體力,不乘power |
| 奧術連鎖 cascade / 殘影層 afterimage(R186) / 戰地搶救 triage / 法力回擊 | 見③ | — | 戰鬥邊界清空 |
| 潛伏 lurk(R242 踏影·潛伏;HUD 標「潛伏」) | 狀態(命中 / 目標挑選) | 維持中:敵人命中你 −0.30、有友方時打你 0.55→0.15;逐輪旗標 `held`(維持檢定通過才有)、`rounds`(已潛伏回合數,餵維持檢定的遞減) | 🔴`combat.BATTLE_LOCAL_KINDS`:入戰 / 離戰整包清、不入存檔;同時至多一份(`lurk_enter` 冪等) |
| **同伴戰力(Tier 2 類玩家)** | 生成時導出 | 傷=`attack_damage(裝備傷+flat淬鍊, 同伴武器技能≤80, 同伴力量)`·甲=`worn_armor_base(裝備甲, 同伴護甲技能)`+flat淬鍊 | 🔴走**共用玩家公式**·生成時烘焙進 Creature(非新戰鬥軸);無裝→模板數(byte-identical)·武器傷不設天花板(技能≤80 為紅線閘·守單同伴孤立牆)·**附魔完全比照玩家**(`_gear_weapon_item` 派發·charges 共用玩家池);裝上裝備移出背包(sink) |
| **同伴戰術傾向**(功能性·非數值)| 目標/仇恨 | bulwark→自施 taunt(吸火)·skirmisher→集火最低血敵·vanguard→隨機 | 羈絆階解鎖·永久(`companion_build`)·**零新戰鬥數值**(複用既有 taunt/目標選擇)·召喚物不適用 |

### 永久/隨階級(公會福利,取最強 _best_perk)
| 福利 | kind | 數值 |
|---|---|---|
| 達貢之佑 conjure_boon | 召喚增益 | HP×(1+per_rank0.1×階,cap0.6)+駐留 |
| 聖光眷顧 restoration_boon | 續航回復 | 治療×(1+0.07×階,cap0.35),乘在溢盾前 |

### 全域施法調變
| 效果 | kind | 數值 |
|---|---|---|
| 力竭法效折減 cast_fatigue_power_factor | 傷害/續航/減傷 | 〔R235 改曲線〕1.0−c(r)×0.25,c(r)=`fatigue_curve`=((0.5−r)/0.5)^1.5(r≥0.5 → 0):體力過半×1.0、空體×0.75,中間非線性(r=0.3→×0.937、0.1→×0.821);乘進 _power(damage/heal/shield/ward/imbue/empower/summon HP 一致削) |
| 體力不足閃避折減 fatigue_evasion_factor(R235;取代 R141「fatigue≤0 → ×0.5」歸零一步砍半) | 命中(扣敵命中) | ×(1−c(r)×0.5):過半×1.0、空體×0.5(= R141 原值),中間走同一條 `fatigue_curve`(r=0.3→×0.87、0.1→×0.64);乘在閃避總和上、夾 EVASION_TOTAL_CAP 之前、R232 超重乘數之前(`combat.player_evasion` 單一出處,resolve_attack 與標籤「閃避−N%」預覽共用);R191「來不及閃」仍歸零;命中同曲線:−0.25·c(r)(`fatigue_hit_penalty`) |
| ★法術威力 `magic._power` 組成(R67 曲線·**R214 屬性依學派**) | 傷害/續航/減傷 | (0.7+技能/150+里程碑+奧術連鎖)×**屬性威力**×(1+法袍套裝+法杖焦點+誓福)×力竭;屬性威力曲線:≤50 ×1.0、100 ×1.30、過 100 漸近 +45%;**屬性 = skills.json 該學派 `attr`**:毀滅 / 召喚=智力、恢復 / 變化 / 神秘=意志、幻術=魅力(幻術只有號令吃威力);智力另管魔力池(×2) | 不吃威力:凝神 / 聖化領域 / 束縛兵刃 / 控制類效果;亡者攻擊 `undead_attack_scale` 沿用智力(召喚系) |

---

## ⑤ 其餘永久層:星座 / 種族 / 陣營經濟 / 坐騎 / 精神飽滿 / 旅店飽食

### 出生星座(建檔加屬性,夾[1,CAP];★power 每日一次走 power_last_day)
| 星座 | 加成 |
|---|---|
| 戰士 | str+5 耐+5 ‖ 法師 int+5 magicka+50 ‖ 竊賊 敏+5 速+5 幸+5 ‖ 淑女 魅+10 耐+5 ‖ 駿馬 速+10 |
| 領主 | 耐+5、**火抗−25▼**、每日 heal 60 ‖ 學徒 int+5 magicka+100、**magic抗−50▼** ‖ 巨魔像 magicka+150、被動 spell_absorption(魔力不自然回復▼) |
| 儀式 | 魅+5、每日 heal80+清dot ‖ 戀人 敏+10、每日麻痺3回(solo 65% 機率抵抗,R44) ‖ 陰影 每日必定脫戰 ‖ 塔 幸+5、每日下次撬鎖必成 ‖ 蛇 每日對敵毒8×4+汲25HP |

### 種族(屬性/技能/抗性各自相加;★argonian 毒抗100=免疫)
高精靈(int/will+10、magicka+100、毀滅+10…、疾抗75)、木精靈(敏/速+10、弓+10、疾/毒抗75)、暗精靈(速+10、毀滅+10、火抗75)、諾德(力/耐+10、鈍+10、霜抗50)、帝國(魅+10、辯/商+10)、布萊頓(int/will+10、復原+10、magicka+50、magic抗25〔R65 下修〕)、紅衛(力/耐+10、刃+10、疾/毒抗75)、獸人(力/耐+10、鈍/重甲+10、magic抗25)、亞龍(速+10、安全+10、★毒抗100/疾抗75)、虎人(敏+10、徒手+10)。

### 陣營經濟 perk(取最強同類,非會員=0,隨階級成長)
戰士團軍械庫折扣(買武器/護甲 0.05/階,cap0.35)、法師團法術折扣(0.08,cap0.45)、盜賊團銷贓(0.07,cap0.4)、黑暗兄弟會洗白賞金(0.12,cap0.7)、戰友團傭兵折扣(0.08,cap0.5)。

### 坐騎(乘騎中被動;★衝鋒不走 sneak_mult)
| 效果 | 數值 |
|---|---|
| 旅速 | 戰馬+0.10/獵馬+0.18/法駒+0.12 ‖ 鞍袋負重 戰馬+80/獵馬+30/法駒+40(非資源不recompute R25) |
| 獵馬規避遭遇 0.35、開場騎射閃避0.15×3(獵馬+弓) | 法駒法術傷+20%(騎乘作戰) |
| 戰馬衝鋒踐踏 | mult_spear2.2、mount_dmg14;★不走sneak_mult,對首領沒有單擊上限(R247;實測一擊死 0~2%);改必跑sim(R25) |

### 精神飽滿 well_rested
技能 xp×1.25,持續24遊戲時(★R110:在有「舒適臥房」擴建的自家安睡→36時;**只延時長不動倍率**,巢穴/藏身處仍24);★只乘xp不寫base(R25),再休息=刷新不疊。

### 旅店飽食 meal(R231 階段 3;單槽限時增益 `char.meal`,絕對小時到期,新菜取代舊菜)
旅店點餐(通用 5 + 本省名菜,共 24 道;乾糧 4 / 熟食 10 / 名菜 25 金,耗 1 小時)→ 24遊戲時內**休息回復 ×1.5**(體力/生命/法力;**時間感知**:只有落在窗口內的休息小時加成,`main.rest_outcome(..., now)`,預覽=實擲)+ 每道至多一個非戰鬥附帶:腳程(`world.travel_factor` 最後一項,−10%/−15%,仍夾 floor 0.5)/ 休息法力回復(×1.75/×2)/ 抗疾病(`magic.entity_resist` 的 disease 鍵 +15/+30)/ 負重(超重修正;`inventory.max_weight_parts` 的 `meal` 項,上限 +20,只有熟食燉牛肉)。★**刻意不給屬性/技能**:魅力(personality)經 attr() 流進議價·幻術威力·安撫;★負重:R231 當時刻意不給(那時沒有超重懲罰),R232 補上懲罰後由超重修正加回(使用者「②加」);限時加成=暫時多揹,消退後上限掉回去 → 到期前 `encumbrance.EXPIRY_WARN_HOURS`(2)小時預警(`main._warn_lapse`,見「超重懲罰」);★不補血、不致死、吸血鬼/獸形不能吃;★無飽食=全部逐位元組同舊;改 REST_MULT / MEAL_HOURS 必重跑 `sim_camp.py meal`。★抗疾病鍵同時是吸血熱 / 狼人熱的感染率(`combat` 的 infect 讀 `entity_resist` 的 disease 鍵):一般種族 +30 → 感染率 ×0.70;**疊到總疾病抗 90 為止**(`meals.RESIST_CAP`,對抗審查發現「疾病抗本來 75 的四個種族 +30 即完全免疫」→ 使用者 2026-11-30 裁示 (b)):高精靈 / 木精靈 / 紅衛人 / 亞龍人最多到 90 = 不免疫,原本就 ≥ 90 的來源(吸血鬼 / 狼人的免疫)不被拉低;選單 / HUD / 戰報顯示受上限影響後的「實際 +N」。★飽食到期由 `_expire_meal` 在每圈 / 長途每跳起點 / 休息每段結束收(讀取端不查到期)。

### 在地商誼 trade_pact(R110 房產擴建)
本省商人**買價**×0.95(省內布林不疊加;賣價不碰;插反套利地板前→恆不倒掛);藥草園=材料供給非增益(value cap 10·零XP)。

---

## ⑥ 藥水 / 消耗品(一次性,夾各自 max;★限時增益例外,見表末)

| 物品 | kind | 數值 |
|---|---|---|
| 治療藥水(固定) | 續航回復 | minor 25 / 普 50 |
| 魔力藥水(固定) | 續航回復 | minor 25 |
| 自製藥水 brew(煉金) | 續航回復 | round((eff_a+eff_b)/2×factor);factor=(0.6+煉金/100)×(1+potion_potency);kind∈heal/restore_magicka/★restore_fatigue(僅煉金可得) |
| ★限時增益藥水 brewb(煉金·R30) | **限時**強化(獨立層,非一次性) | 量=round((eff_a+eff_b)/2×factor),時長=round(2×factor) 小時;走獨立 `potion_attr_bonus/potion_skill_bonus/potion_resist` 層(聚合於 attr()/skill()/entity_resist(),**絕不寫 base**);kind:強化屬性 `fattr_*`/強化技能 `fskill_*`/抗元素 `resist_*`;**疊加=同(kind,param)取最強+取較晚到期,非相加**;**可釀池排除 strength+武器技能**(結構避刺客紅線,免 sim);每圈 `potion_buff.update` 清過期 |
| ★實用/幻術魔法限時自我增益 `char.spell_effects`(R104·**戰鬥外**) | **限時**社交/潛行/探索(獨立層·**無推導快取**·helper on-the-fly·絕不寫 base) | `魅惑 charm`(6h·說服/套話+0.12·化解衛兵/賞金+0.10·議價+0.08·偷竊得手+0.10 且失風賞金×0.7)/`隱形 invisibility`(3h·**入戰重獲偷襲先機**〔首擊照常吃首領戒心〕·旅途遭遇×0.4·繞城門盤查/圍捕·**入戰即破**)/`羽落 feather`(6h·負重+50)/`偵知 detect_life`(6h·下場遭遇揭敵情+scouted·消耗)。疊加=同 kind 取較晚到期;每圈 `spellfx.update` 清過期。**旋鈕**:`spellfx.CHARM_*/INVIS_ENCOUNTER_FACTOR/FEATHER_CARRY_BONUS`(改必先問使用者) |
| ★九神祝福 `char.divine_blessing`(R107·**排他單槽限時**·非藥水=祭壇祈禱) | **限時**單神祝福(獨立層·attr/resist 走推導快取·功能面 getter on-the-fly·絕不寫 base) | **同時只能持有一位神的祝福,拜新壇即整包覆蓋**(單槽 dict 結構性保證);時長 `divines.BLESSING_HOURS=48`;祈禱附帶淨疾(diseases.purify);**德行閘**=惡名不高於名聲且本省無賞金,否則拒賜福。九神:阿卡托什 速度+10/蒂貝拉 個性+10/朱利安諾斯 智力+10/塔洛斯 力量+10(皆 `divine_attr_bonus`·recompute 資源)·阿爾凱 疾病抗+30(`divine_resist`)·凱娜瑞絲 旅行減項−0.10(travel 鏈·floor 0.5)·瑪拉 cast 治療+15%(與騎士團 restoration_boon 相加)·斯丹達爾 格擋姿態卸力+0.10(R137 遷入 `_guard_stance_factor`·原掛手動格擋已移除·總夾 0.60)·澤尼薩爾 買價×0.90(只買價·反套利地板恆守)。每圈 `divines.update` 清過期。**旋鈕**:`divines.BLESSINGS/BLESSING_HOURS/BLOCK_FLOOR`(改必先問使用者;塔洛斯力量有 R92 sim 先例·sim fixture 空槽 → byte-identical)。**R115 神之選民深線**:各神祭壇另接一條**永久誓福**試煉(專屬 d5 boss+地城·結局授永久誓福·走通用 `boon_*` 層〔非限時·比照戴德拉誓福〕·**依各神神格按原典賜加成、守 R45 紅線無 sneak/武器技**)—— 阿卡托什「時龍之契」end+10/will+6/魔抗+15/magicka+20·塔洛斯「人皇之佑」str+10/end+6/heavy_armor+10/魔抗+10·阿爾凱「輪迴之佑」end+10/will+6/restoration+10/抗疫+25·朱利安諾斯「睿智之佑」int+10/will+6/mysticism+10/魔抗+10/magicka+20·斯丹達爾「慈憫之佑」end+10/will+6/block+8/restoration+8/魔抗+10·澤尼薩爾「豐饒之佑」per+8/luck+8/mercantile+12/魔抗+10·凱娜瑞絲「天穹之佑」agi+10/speed+6/athletics+10/電抗+15·瑪拉「慈愛之佑」per+10/will+6/restoration+12/魔抗+10·蒂貝拉「美之佑」per+10/will+6/speechcraft+8/illusion+8/魔抗+10 |
| ★安撫 calm(R104·illusion·戰鬥控場·非上表增益層) | 敵方失能(走 `is_incapacitated`) | 走 `magic.apply_control("calm")`(敵 active_effects{kind:calm,turns})·**成功率 `formulas.calm_chance` 隨敵數非線性遞減**(1敵85%→4敵21%·CALM_*)·**solo boss 完全免疫**(非機率)·去重防延長·全敵 calm→「從容離去」免檢定脫戰 |
| 塗毒/毒藥(▼對敵) | 傷害/控場 | **五型**(R31):dot per_turn×(3+延長) / 麻痺 clamp(1+煉金//50,1..3) / **衰毒 weaken**(敵攻勢−10..35%) / **遲緩 slow**(速度與命中−10..35%;互動戰鬥中速度只影響逃跑 / 潛行撤退機率,先攻順序僅 `auto_resolve`) / **懼毒 fear**(短暫失能 1..2 回);特殊毒型需里程碑解鎖(`poison_unlock`),否則退回 DoT;塗層 charges=poison_charges+里程碑,控制型(麻痺/懼)半量、遲緩−1;**麻痺/懼毒對 solo BOSS 高機率抵抗**(R44) |

---

## 🔴 餵進偷襲倍率 / 碰戰鬥紅線的增益(專節)

### sneak_mult 鏈(combat.py:352-357,**相乘**)
`base = sneak_attack_multiplier(sneak) × archetype_sneak_bonus × night_mother × armor_sneak_mult_factor`(R242:原第四因子 `(1+影刃0.20)` 已移除 —— 影刃改為「割喉」戰技)

| 來源 | 數值 | 性質 |
|---|---|---|
| 武器流派 archetype_sneak_bonus | 匕首×1.6、弓×1.3、其餘×1.0 | 乘進鏈 |
| 夜母祝福 night_mother | ×(1+0.03×db_rank),聆聽者×1.18 | 乘進鏈 |

### 三道煞車(缺一不可,守 R07/R15)
1. **>3 敵潛匿大減** — 群體規模反制;
2. **隱遁耗體** — vanish 須花一回合且受強敵死咬遞減;
3. **SOLO_WARINESS=0.30(首領戒心,R247)** — 對單體首領,偷襲倍率超過 ×1 的部分打七折(例:×3.0 → ×2.4);達貢三形態為 0(靠物理抗性)。這是折扣、不是上限:程式裡沒有任何單擊上限。守衛 `sim_burst.py`。

### 加在最後的元素/破甲(偷襲**不放大**)
weapon_element 附魔、奧術灌注 weapon_imbue、共鳴一擊 resonance、武器流派 power(偷襲倍率**之前**算但不吃倍率)、deathmark 破甲(僅 follow-up,`not sneaking` 閘 → 開場永不受惠,最終 pen 夾0.85)。

### 結構性免疫紅線
- **獸形 sneak_attack=False**(main.run_battle 守門)→ 狼人 +str 巨幅近戰不碰偷襲倍率;
- **斯庫瑪/月糖/達貢之力**刻意不碰 strength/sneak/武傷倍率(R20)——但 str 仍經 attack_damage 放近戰**基礎傷**(與吸血同性質,非偷襲倍率);
- **麻痺 + 懼毒**(武器附魔/法術/塗毒):solo boss 65% 機率抵抗(R44·原 R15/R31 完全免疫,防反鎖王;R31 補上塗毒命中路徑原缺的 solo gate);
- approach_bonus/prep_bonus 只動「搶開場頻率」,不放大倍率。
- **完全免疫某元素(抗性使傷害係數 ≤ 0)→ 該元素的附帶狀態也不掛**(2026-12-09 / 12-10;`magic.element_immune` 單一判準):玩家方施加(法術 / 刃 / 附魔 / 共鳴一擊 / 召喚物 / 武器塗毒〔毒〕)打免疫目標,與怪物招式 `on_hit` 打免疫的玩家(火 / 冰 / 雷 / 毒 / 魔法〔魔抗 ≥ 100〕;`combat._on_hit_nullified`)皆然。例外(使用者決定):里程碑「衝擊餘波」、沒有元素的招、出血 / 物理。(魔法類最初不納入,理由「魔抗 100 幾乎做不到」經對抗審查查證不成立,2026-12-10 使用者改為納入。)玩家要完全免疫的難度因元素而異:阿爾戈尼亞毒抗 100 是天生;黑暗精靈火抗 75 + 一個來源(烈焰之主 +60 / 十字軍護心 +50);其他要堆疊多件(單一抗元素附魔護甲每件至多 12、飾品至多 18;藥水至多約 22、只取最強一瓶;神殿 +25 / 6 小時),諾德冰抗 50 再補 50 點至少 3 個來源;魔抗層靠任務神器:救主之皮 50 + 靈破者 45(或十字軍聖壁 30,再加布萊頓 25)就 ≥ 100,此時火 / 冰 / 雷 / 魔法全免(傷害歸零、附帶狀態也不掛)。
- **被吸收的那一擊 = 整招沒作用**(2026-12-10 續三;`combat._on_hit_nullified(absorbed=True)`):巨魔像座(50%)與布萊頓龍皮(25%)吸收掉的火 / 冰 / 電 / 魔法招式(魔抗能抵抗的法術類;**毒元素招不吸**:毒與疾病只吃自己的抗性、魔抗無效,2026-12-11 起噴吐 / 吐息 / 孢子 / 黏液 / 咒擊 / 爆發類的毒元素招〔現 13 條 / 9 隻怪〕不進吸收,神秘結界也不先吃它;毒牙 / 毒刺 / 毒爪 / 纏絞這 16 條身體接觸的招稍後改成物理傷害 + 毒 DoT,物理招本來就不進吸收),傷害歸零、回法力,招式附帶的狀態也不掛、感染 / 疾病也不傳(後者是對抗審查補的:jungle_toad / moor_witch / sand_adder 的單招帶疾病;修前吸收的命中燃燒仍掛上約 51%,與沒被吸收的 52% 一樣,和上一條「完全免疫」不一致)。例外(使用者決定):吸魔結界(神秘法術)是「池子先吃一段傷害、吃不完照扣」,不是整招被吸走 → 狀態照掛;沒有元素的招不會被吸收,狀態照掛。

> 改任一上述常數 → **必跑 `PYTHONPATH=. python3 sim_assassin.py`**(守偷襲不秒 solo boss、群體反制、麻痺 solo 機率抵抗紅線)。

---

## ▼ 減益小節(debuff;增益的鏡像)

### 對敵 debuff(戰鬥內臨時)
| debuff | kind | 數值 | 聚合 |
|---|---|---|---|
| 挫志 weaken(demoralize/衝擊餘波) | 削敵傷害 | demoralize ×0.6(4回);只乘怪 | 取最強(min,夾≥0.1),可dispel |
| 陣腳大亂 stagger | 降敵命中 | −0.30 命中(impact 35%觸發;**釘錘/戰錘 archetype 命中 20% 內建**·R41·`_ARCHETYPE_BUILTIN_STATUS`·R44 後軟控不免 solo·boss 照吃) | binary,覆寫turns,可dispel;R242 影刃·割喉對首領「再劃一刀」也走 `apply_control` 重施 |
| 持續傷 dot(ignite/poison_cloud/frost_nova/bleed) | 持續傷 | ignite 8+6×3、poison_cloud 6×4、frost_nova 16+4×2、bleed×3(匕首偷襲殘響:2+sneak//25+alchemy//40,3 回) | 各一條獨立;AoE每敵獨立dict(R17);R242 割喉對首領 `magic.refresh_bleed` 刷新**同一道**(magnitude / turns 取較大、不疊第二道) |
| 麻痺 paralyze(mass/附魔) | 失能 | 群麻2回、附魔1回;is_incapacitated | 🔴solo 65% 機率抵抗(R44·原 R15 免疫);AoE獨立dict |
| 恐懼 fear(fear/rout/懾心) | 失能 | 2回不敢進攻 | 玩家可意志抵抗;可dispel;**solo BOSS 65% 機率抵抗(R44·原 R31 全路徑免疫:法術/塗毒/里程碑)** |
| 擒魂 soul_trap(單/群) | 標記 | 4回;擊殺給對應充能靈魂石 | 不在 _DISPELLABLE |

### 怪物對玩家的 debuff · 回合計法(R181;改控場/護盾 turns 前必讀)
規則(使用者拍板):**`turns: N` = 持有者的 N 個行動**(照字面);debuff 在持有者自己回合結束 −1,buff 在持有者的**對手**回合結束 −1。引擎每回合固定「玩家 → 同伴 → 敵人」,tick 在敵人階段之後,故玩家/同伴 buff 與玩家對怪物施加的 debuff 本就照字面;需補償的只有下表:
| 情境 | 補償 | 結果 |
|---|---|---|
| 怪物 on_hit 對**玩家**施控場(fear/paralyze/stagger/weaken/slow/benumb) | `combat.py` on_hit 分支 `turns+1`(dot 不補:逐回合結算;召喚物→敵人不補) | t1 恐懼/麻痺=損失 1 個玩家行動;t1 踉蹌=1 個玩家行動命中 −0.30;t2 衰弱/遲緩/凍麻=2 個玩家行動。同種硬控去重 → **同種**連續損失上限 1(跨種可串連,現資料不可達) |
| 敵方支援施**護盾**(R87) | `ENEMY_SHIELD_TURNS_BONUS=1` | 護盾涵蓋對手 N 個階段;再生(回復次數本來 N 次)與號令(看自己出手數)換時鐘不變,**刻意不補** |
| 防守側反制:敵人階段對怪物施加(持有者=怪物自己的階段) | stagger 資料用 `turns:2` 撐過 tick(=怪物下一擊);**盾擊破勢 weaken 在施加處 `weaken_turns+1`**(R182;資料 `weaken_turns:N` = 怪物 N 次出手) | 盾擊/荊棘 stagger、閃身反打 counter_stagger(R181 由 1 改 2;原為死機制)=怪物下一擊;盾擊破勢 weaken 0.15 × 2 次出手(R182 由 1 次修為 2 次) |

- **怪物天生吸血 `attack.lifesteal`**(2026-12-11;例:吸血鬼宗主的汲血爪擊 30%):回血 = 造成傷害 × 比例,夾本擊實傷與血上限(與武器吸血附魔同公式,預設 `formulas.WEAPON_VAMPIRIC_FRACTION` 0.30);無血肉之軀(bestiary 標 `bloodless`:白骨 / 幽魂 / 構造 / 元素 / 魔神 / 植物 / 不死〔含吸血鬼〕;與毒免疫分開)沒有血可汲 → 不回,**玩家看身體**:已轉化的吸血鬼無血肉(汲不到你、撕裂傷掛不上),其餘玩家有血(阿爾貢人毒抗 100 不算無血肉);傷害 0(被吸收 / 免疫)不回;不吃任何抗性;戰報「🩸 X 汲取了 Y 的血」(武器吸血仍是「兵刃汲血」)。
- **怪物 on_hit 撕裂傷(流血 DoT)**(2026-12-11;棕熊 / 沼澤巨鱷「血盆撕咬」、刀刃密探 / 落魄的騎士 / 懸賞獵殺者 / 傭兵追蹤者共 7 招):流血不吃任何抗性,但**無血肉的防守方掛不上**(`combat._on_hit_nullified` ③:已轉化的吸血鬼玩家免疫;與匕首偷襲殘響 / 割喉對無血肉的怪不流血同一條標準);其餘玩家照舊。

### 對玩家自身懲罰(身分/星座代價)
吸血鬼火弱點(−10/階)、陽光灼傷、學徒座 magic−50、領主座 火−25、巨魔像魔力不回、斯庫瑪戒斷(屬性 −18/煉金 −18)、壁壘攻擊耗體×1.20、過載 cost×1.30、武器流派 recoil 自損、瞄準射蓄力/箭雨齊射 雙倍攻擊耗體。

### 超重懲罰(R232;負重 > 上限 → 身體「很難正常發揮」;`systems/encumbrance.py` 單一出處)
o = (總重 − 上限) ÷ 上限(上限 = 力量×5 + 羽落術〔限時 +50〕+ 飽食負重菜〔限時 +20,超重修正〕+ 騎乘鞍袋;總重含穿戴裝備、不含房產倉庫與同伴裝備);**非線性** u = min(o, 1)^1.5(`POWER`;10% 內幾乎無感、25% 有感、50% 痛、75% 起癱瘓、100% 達最大 —— 再多背不更糟也不變輕)。總重 ≤ 上限 + `EPS`(1e-9)視為沒超重:小件重量(0.1 / 0.2 / 0.3)的浮點加總會多出 3e-14,不可把「剛好滿載」誤判成超重 1%。u = 1 時的最大值 / 掛法(**全部後夾**:不被各自既有上限遮蔽、不改任何上限):旅行時間 +100%(`world.travel_factor` 夾 floor 0.5 之後再 ×(1+u))· 攻擊 / 隱遁 / 施法體力消耗 ×3(`combat.attack_fatigue_cost` / `player_vanish_cost(player, gamedata)` / `magic.spell_fatigue_cost`)· **R233 起招式的固定耗體同乘**(`encumbrance.scaled_fatigue(char, gamedata, base)` 單一出處,乘在成本計算端、閘 / 標籤 / 扣除同一個整數、`round`;沒超重原樣回傳):搏命連斬 30 / 崩勁釋放 20 / 蓄力重擊 10(舉起時;R245)/ 借風騰挪 6 / 盾牆維持 6·每回合 / 致命烙印 15 / 戰旗 10 / 號令 12 / 魅惑凝視 10 / 恫嚇之嚎 25;**不乘**:盾反耗體(被動、玩家無法拒絕,高超重變負資產 → 另案)、變回人形(力竭後遺症)、非戰鬥(撬鎖 / 練習 / 圍城方略 / 煉金嚐一口)、鐵布衫體力化傷(傷害轉換)、死碼 `player_block_cost`;固定耗體不吃運動折扣(本來就不吃),超重只加不減;AST 登記表守衛見 `tests/test_fixed_fatigue_r233.py`· 逃跑與潛行撤退 −0.60(夾限之後再減,不低於既有下限 `FLEE_FLOOR` / 0.10)· 命中 −0.30(`combat._hit_chain` 後減,夾 0.05,同踉蹌 / 遲緩 / 凍麻,放在偷襲下限之前)· 閃避 ×0.40(`resolve_attack`:閃避總和先夾 `EVASION_TOTAL_CAP` 再乘)· **入場潛行 −0.60**(`combat.stealth_approach_chance`:`formulas.stealth_approach_chance` 的 [0.05, 0.97] 夾限之後再減,不低於 `APPROACH_FLOOR` 0.05;選單預覽與 `try_stealth_approach` 實擲共用)· **偷襲傷害 ×0.40**(`resolve_attack` 偷襲命中與 `sneak_damage_range` 在最後才乘 (1 − 0.60u),只乘偷襲命中、不碰普攻;獨立於穿戴護甲重量折扣 `armor_sneak_mult_factor`,「無聲披掛」只免護甲噪音、不免背包超重)〔2026-12-03 使用者「入場潛行選甲」並追問「為什麼偷襲傷害不動?」→ 兩者一起吃超重;係數對照逃跑 / 閃避〕。階段名(顯示用):≤25% 吃力 / ≤60% 沉重 / 以上不堪重負。效果文字單位統一:相對變化「×倍率」(旅行時間 / 耗體 / 閃避 / 偷襲傷害)、絕對變化「−N 點」(命中 / 逃跑 / 入場潛行);旅行時間是名目係數,實際逐跳取整成整數小時(短程要超重得很重才變長)。長途自動趕路每跳起點收所有到期限時效果(羽落術到期當跳就開始超重)並於每跳後提醒。★沒超重 = 每個存取函式恆等值(×1.0 / −0.0)→ 呼叫端逐位元組同舊;sim 構築只佔容量 2%~20%(`test_overload_r232` 鎖死)→ 所有 sim 基準不動;★只有玩家;戰利品仍無上限入袋(37 處 `add_item` 只有買 / 馬廄長槍 / 倉庫取出 / 訂貨取貨檢查 `can_carry`),靠懲罰自限;房產倉庫與同伴裝備不計重 = 玩家的減重出口;量測工具 `sim_overload.py`。 ★到期預警(超重修正):限時負重加成(羽落術 / 飽食的負重附帶)到期後可能突然超重 → `encumbrance.lapse_outlook` 是純讀展望(假設該加成單獨消失),`main._warn_lapse` 在剩 `EXPIRY_WARN_HOURS`(2)小時內預警一次(暫態旗不入檔),HUD 限時增益標籤加註「到期後超重」、休息提示加一行;不改任何數值、零 rng。★玩家文字 2026-12-03 起統一「超重」(原「超載」,與毀滅 100 里程碑「過載」太像)。

---

## 🎓 畢業角色「疊滿」概覽(可同時掛多少永久層)

一個達貢化身(非吸血/狼人,純永久路線)畢業時的**永久增益層帳**:

| 層 | 屬性 | 技能 | 抗性 | 資源上限 |
|---|---|---|---|---|
| **達貢之力** | str+18 will+12 end+12 | dest+10 conj+8 | fire+60 | magicka+25 |
| **里程碑 fortify** | +4~+6/屬性(如 str+5) | +6~+10/技能 | magic+10~15、disease+25~30 | (經 attr 衍生) |
| **里程碑 passive_armor** | — | — | — | 護甲值 +4~20(多源相加) |
| **裝備附魔(飾品3槽+護甲)** | attr+5~7 | skill+8~12 | element+20~30%/件 | health/magicka+12~19 |
| **護甲套裝(1套)** | (dwarven end+10) | (leather/glass+15) | (ebony/dragonscale) | health+60/magicka+110 |
| **淬鍊** | — | — | — | 武+10傷、甲+5/件護甲值 |
| **種族(如布萊頓)** | int/will+10 | restoration+10 | magic+25(R65) | magicka+50 |
| **星座(如法師座)** | int+5 | — | — | magicka+50 |
| **陣營/坐騎/精神飽滿** | — | — | — | 旅速/負重/xp×1.25/經濟折扣 |

**全部獨立相加**(各層寫專屬 `*_bonus`,聚合於 attr()/skill()/entity_resist()/recompute_max_resources,**絕不寫回 base**)。

**若改走吸血/狼人路線**(與達貢可並存,彼此互斥於吸血↔狼人):
- 吸血 T3 再疊 str/speed/will+15、sneak/illusion+15、frost+30(但 fire−30 弱點,可被達貢 fire+60 抵成淨+30);
- 狼人變身則**整套裝備層被換成獸力**(str+42/血+160/獸甲4)——是換層不是加層。

**偷襲倍率上限**仍由三道煞車鎖死:無論疊多少元素/破甲/基礎傷,solo boss 開場單擊**永遠夾在生命上限 40%**,>3 敵潛匿大減,麻痺對 solo 為 65% 機率抵抗(R44)——畢業也打不破。
