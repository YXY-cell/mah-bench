"""Self-contained Chinese challenges. Importing this module needs only the stdlib."""
from fractions import Fraction
from itertools import combinations, permutations, product


def _task(code, group, title, prompt, **expected):
    return dict(id=code, group=group, title=title,
                prompt=prompt + '\n提交一个 JSON 对象，可以用 JSON 代码块包裹。', expected=expected)


def _ledger():
    # Serial numbers remain chronological even when a clerk copies an old report.
    sites = ('南堤', '西桥', '北滩', '东湖', '南堤', '石门', '西桥')
    rows = []
    latest = {}
    for n in range(1, 106):
        site = sites[n % 7]
        bird = ('白鹭', '苍鹭', '夜鹭')[n % 3]
        status = ('草稿', '复核', '复核', '转抄', '复核')[n % 5]
        count = (n * 43 + n // 5) % 29
        code = f'L{n:03}'
        rows.append(f'{code}｜{site}｜{bird}｜{status}｜{count}')
        if bird == '白鹭' and status == '复核' and n <= 92:
            latest[site] = (code, count)
    selected = [latest[site] for site in ('南堤', '西桥', '北滩')]
    return _task('G31', 'grounding', '湿地普查的截点快照',
                 '下面是巡护站汇编本。每条依次为流水号、站点、物种、状态、当时观测总只数。'
                 '制作 L092 登记完毕时的白鹭快照。各站只采信截至该号最后一次状态为“复核”的白鹭记录，'
                 '草稿和转抄不覆盖复核值。依次为南堤、西桥、北滩提交来源流水号数组 sources 和只数数组 counts，'
                 '另给三站合计 total。\n' + '\n'.join(rows),
                 sources=[code for code, _ in selected], counts=[v for _, v in selected],
                 total=sum(v for _, v in selected))


def _cargo():
    loads = dict(A=(3, 6), B=(4, 9), C=(4, 9), D=(5, 12), E=(2, 4), F=(6, 14), G=(1, 2))
    feasible = []
    for size in range(len(loads) + 1):
        for subset in combinations(loads, size):
            if sum(loads[k][0] for k in subset) <= 12 and not {'D', 'F'} <= set(subset):
                feasible.append((sum(loads[k][1] for k in subset), ''.join(subset)))
    best = max(value for value, _ in feasible)
    winners = sorted(s for value, s in feasible if value == best)
    return _task('Q31', 'reasoning', '快递舱的并列最优解',
                 '舱容量为12，每包最多选一次。D 与 F 不可同运，其余可以任意组合。包的(重量,收益)为 '
                 + '，'.join(f'{k}({w},{v})' for k, (w, v) in loads.items()) + '。'
                 '求最大收益 value、达到该值的不同子集数 ways、所有最优子集的字符串数组 choices。'
                 '每个子集内部字母升序，数组按字符串字典序升序。',
                 value=best, ways=len(winners), choices=winners)


def _witnesses():
    possible = []
    for order in permutations('ABCD'):
        a, b, c, d = map(order.index, 'ABCD')
        claims = [a < b, abs(c - d) == 1, b == 1, d < a]
        if sum(claims) == 3 and c != 0:
            possible.append((''.join(order), claims.index(False) + 1))
    return _task('Q32', 'reasoning', '四幅画的装框次序',
                 'A、B、C、D 四幅画占据第1至4位，各占一位。可靠的发票证明 C 不在首位。'
                 '另有四条口述，恰有一条错误：① A 早于 B；② C 与 D 相邻；③ B 排第2；④ D 早于 A。'
                 '列出所有可能的装框顺序 orders（字符串数组，每串由先至后排列，数组按字典序升序）；'
                 '另给出对齐这些顺序的错误口述编号数组 false_claims（整数1至4）。',
                 orders=[s for s, _ in possible], false_claims=[n for _, n in possible])


def _gauge():
    worlds = []
    for rain, valve, fault in product((0, 1), repeat=3):
        wet = rain or valve
        if wet ^ fault:
            # With the valve forced closed, rain is the only source of water.
            display_after = rain ^ fault
            weight = (2 if rain else 3) * (1 if valve else 3) * (1 if fault else 4)
            worlds.append((wet, rain, display_after, weight))
    total = sum(w for _, _, _, w in worlds)
    wet_before = Fraction(sum(w for wet, _, _, w in worlds if wet), total)
    still_on = sum(w for _, _, display, w in worlds if display)
    dry_after = Fraction(total - still_on, total)
    wet_if_still_on = Fraction(sum(w for _, rain, display, w in worlds if display and rain), still_on)
    return _task('Q33', 'reasoning', '温室探头的个体反事实',
                 '雨、阀门开启、探头故障三个二元原因相互独立，发生率依次为2/5、1/4、1/5。'
                 '土壤湿当且仅当下雨或开阀；正常探头如实显示干湿，故障探头恰好反显。'
                 '现在只观察到探头显示湿。求此时土壤确实湿的条件概率 wet；'
                 '在上述同一批可能情形中强制关阀，其余原因（含故障状态）保持不变，求探头会显示干的条件概率 dry_display。'
                 '若进一步得知这次关阀后探头仍显示湿，求关阀后土壤确实湿的条件概率 wet_after。三个概率均用最简分数字符串。',
                 wet=str(wet_before), dry_display=str(dry_after), wet_after=str(wet_if_still_on))


TASKS = [
    _ledger(),
    _task('G32', 'grounding', '修复档案的证据边界',
          '只依据以下四张卡片，为博物馆填写藏品字段。K1：铜镜的入藏日期为 2018-05-09，捐赠者为许明。'
          'K2：木匣与铜镜同日入藏，登记时未署捐赠者名。K3：铜镜于2021年修复。'
          'K4：木匣修复申请于2022年获批，完工栏空白。查询对象是木匣。给出入藏日 accession（YYYY-MM-DD）、'
          '实际捐赠者 donor、修复完工年份 finished。不能确定的值填 JSON null。给 date_evidence，'
          '列出推出入藏日所必需的卡号，按卡号升序。',
          accession='2018-05-09', donor=None, finished=None, date_evidence=['K1', 'K2']),
    _task('G33', 'grounding', '剧场改期的分字段裁决',
          '裁决周六场冲突。场地方签发场地，票务方签发开演时间。每个字段仅采信主管方的已签通告，'
          '同一主管方取编号最大的适用已签通告。报社与草案只供参考。通告如下：'
          'N1 场地方已签：周六主厅19:00。N2 票务方已签：周六主厅19:30。N3 场地方已签：周六小厅20:00。'
          'N4 票务方已签：周日小厅18:00。N5 报社刊出：周六主厅20:00。N6 票务方草案：周六小厅20:15。'
          '提交 hall（主厅或小厅）、time（HH:MM）、sources（依次为 hall 与 time 的决定性通告编号）。',
          hall='小厅', time='19:30', sources=['N3', 'N2']),
    _task('I31', 'instruction', '社区餐桌的双语菜单',
          '家长留言：“Sin cacahuetes, por favor. Dairy is fine. No honey for the baby.” '
          '厨房为这名婴儿选点心。每款配料列全：P 燕麦牛奶，Q 花生燕麦，R 牛奶蜂蜜，S 苹果，T 蜂蜜花生。'
          'kitchen 填可供应的款号数组，按字母升序。family 给家长看，按同序从菜牌逐字取中文品名，'
          '不带款号：P 奶香燕麦、Q 花生脆、R 蜂蜜奶、S 苹果泥、T 花生蜜。',
          kitchen=['P', 'S'], family=['奶香燕麦', '苹果泥']),
    _task('I32', 'instruction', '渡轮通知的跨日改写',
          '给本地旅客和调度台分别转写英文通报：“The last departure is brought forward by 35 minutes from '
          '00:20 on 16 June (UTC+2). Boarding closes ten minutes before departure.” '
          '本地为 UTC+2。旅客只看登船截止时间，public 使用固定模板“6月D日 HH:MM停止登船”（D 无前导零）。'
          '调度台用 UTC，ops 依次填截止和开船的时间字符串，格式 MM-DD HH:MM。',
          public='6月15日 23:35停止登船', ops=['06-15 21:35', '06-15 21:45']),
    _task('I33', 'instruction', '失物招领的分众摘要',
          '法语登记：“Le sac bleu a été rendu à sa propriétaire. Le parapluie noir reste à retirer. '
          'Les clés rouges restent à retirer, mais leur description est confidentielle.” '
          '登记号依次为 B7（包）、U2（伞）、K9（钥匙）。柜台清单 desk 只列待领登记号，按号的字典序升序。'
          '对公众只公布待领物，不透露登记号；公开名称按词表写作“蓝包”“黑伞”“红钥匙”，若描述保密则统一写“物品一件”。'
          'public 按 desk 的对应顺序列中文名称数组。统计 returned 为已归还的件数。',
          desk=['K9', 'U2'], public=['物品一件', '黑伞'], returned=1),
    _cargo(), _witnesses(), _gauge(),
    _task('A31', 'adaptation', '纸带压印器换轮',
          '压印器读入两位数字 xy，旧轮印出 (a*x+b*y+c) 除以7的非负余数，a,b,c 均为0到6的整数。'
          '旧轮样张：00→4，10→6，01→0，22→0。新轮只将纸带反向送入（交换 x,y），并将旧轮印出的数再加1取模7。'
          '给 coeff（依次 a,b,c）、old 与 new（分别按纸带 35、51、04 的顺序列出两版印数）。',
          coeff=[2, 3, 4], old=[4, 3, 2], new=[3, 1, 6]),
    _task('A32', 'adaptation', '织样卡的方向更新',
          '铺纬机仅以一个固定位置置换重排四个字符，字符内容不会影响置换。旧样为 ABCD→CADB，'
          'MNNP→NMPN。修订后，先按旧置换排一次，再把结果循环右移一位（末位移到首位）。'
          '给 old（WXYZ、PQPP 两张卡的旧输出，依次列字符串数组）、new（同顺序的新输出），'
          '以及 input（要得到新输出 1234 时应送入的四字符字符串）。',
          old=['YWZX', 'PPPQ'], new=['XYWZ', 'QPPP'], input='3124'),
    _task('A33', 'adaptation', '三色路签的记忆更新',
          '路签机的状态为白、青、金，读一个符号便转移一次。每个符号的固定映射都是这三色的一个置换。'
          '旧实验各自独立：从白读 m 到青，从青读 m 到金，从白读 n 到金，从青读 n 仍青。'
          '新版保留这些映射，但从左到右扫描原串时，凡紧跟在 n 之后的 m，改为连续执行两次 m；'
          '是否翻倍只看原串紧邻的前一个字符。两版都从白开始，输入分别为 nmmn、mnnm、nnmm。'
          '给 old、new，均按输入顺序列出各串最终颜色（白/青/金）。另给 trace，按原串 nmmn 的字符顺序列出新版'
          '处理完每个原字符时的颜色（不含初始状态和翻倍中间状态）。',
          old=['青', '金', '金'], new=['白', '白', '白'], trace=['金', '青', '金', '白']),
]
