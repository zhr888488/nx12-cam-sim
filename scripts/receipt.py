# -*- coding: utf-8 -*-
"""A readable, local-only report derived from the two independent NX journals."""
from pathlib import Path
import json


def render(build,check,result):
    plan=build['plan']; sim=check['simulation']; mesh=result['mesh']; holes=result['bores']
    fmt=lambda a:' × '.join('%g'%x for x in a)
    stock=plan['stock']; shape=fmt([stock[i+3]-stock[i] for i in range(3)])
    lines=['# NX12 离线编程复核','',
           '**'+('拦截：'+'；'.join(result['blocking']) if result['blocking'] else '通过自动初筛，待仿真验收')+'**。未生成 NC，不用于上机。','',
           '- 目标实体 %d 个，排除重叠实体 %d 个。'%(len(plan['targets']),len(plan['excluded'])),
           '- 毛坯：%s，%s mm。MCS 原点 %s，工件偏置 1。'%('模型已有箱体' if plan['stock_id'] is not None else '自动建箱',shape,plan['origin']),
           '- 仿真机床库引用：`%s`。重开未加载组件 %d 个。未附机床运动学装配。'%(plan['machine'],check['unloaded']),
           '- 保存前、独立重开、再生后核对程序顺序、运动签名、长度及刀具。','',
           '|工序|刀号|直径 / 圆角 mm|切削长度 mm|输入 IPW mm³|去料 mm³|过切 / 碰撞|',
           '|---|---:|---:|---:|---:|---:|---:|']
    for op,delta in zip(check['operations'],result['removed_mm3']):
        t=check['tools'][op['tool']]; f=op['nx_findings']
        lines.append('|%s|T%d|%g / %s|%.2f|%.3f|%.3f|%d / %d|'%(
            op['name'],t['number'],t['diameter'],'钻' if t['corner'] is None else '%g'%t['corner'],
            op['cutting_length'],op['incoming_mm3'],delta,f['Gouge'],f['Collision']))
    view=check.get('stock_display',{})
    if result.get('rest_rebuild'):
        lines+=['','清根空刀轨：%s 在首次建件重试后仍为空，已另开 NX 从原件重建，未删减工序。'%result['rest_rebuild']['operation']]
    if plan.get('rest_retries'):
        lines+=['','读取当前三维余料后重新生成：'+', '.join(plan['rest_retries'])+'。未跳过工序。']
    if 'live_frames' in result:
        lines+=['','前台显示 %d 个工序切后状态。每道加工前后体积均与独立重开再生核对；按工序刷新，不是逐插补点仿真。'%result['live_frames']['count']]
    if view.get('box'):
        lines+=['','重开核对原生包容体：关联目标 %d 个，透明度 %d%%，可见小平面体 %d 个。'%(
                view['box']['linked_parts'],view['translucency'],view['visible_facets'])]
    if plan.get('milling_profile'):
        lines+=['','### 铣削设置（仅离线模拟）','','|工序|部件余量 mm|层深 mm|平底步距 %|三维 IPW|转速|切削进给|',
                '|---|---:|---:|---:|---|---:|---:|']
        for op in check['operations']:
            if op['kind']=='CavityMilling':
                lines.append('|%s|%g|%g|%g|%s|%g|%g|'%(op['name'],op['part_stock'],op['depth_per_cut'],
                    op['stepover_pct'],'是' if op['uses_3d_ipw'] else '否',op['rpm'],op['feed']))
        for op in check['operations']:
            if op['kind']=='CylinderMilling':
                t=check['tools'][op['tool']]
                lines+=['','螺旋铣孔：Ø%g，刃长 %g mm，%d 孔，每转 %g mm，转速 %g，进给 %g。按实际螺旋中心、半径、圈数与终点核对，非钻孔循环。'%(
                    t['diameter'],t['flute'],op['feature_sets'],op['pitch'],op['rpm'],op['feed']),
                    '长刃刀仅为仿真定义，未验证实物刀具刚性、装夹和转台行程。']
    if plan.get('pruned_indexes'):

        lines+=['','未写入交付件的零去料分度试切：'+', '.join(plan['pruned_indexes'])+'。保留原编号便于追溯。']
    lines+=['','## 毛坯切削与几何核对','',
            '- NX 最终 IPW %.4f mm³，设计 %.4f mm³，净差 %+.4f mm³。净差不能代替局部检查。'%(
                sim['final_mm3'],sim['target_mm3'],result['net_mm3']),
            '- IPW → 目标、目标 → IPW 的最大采样距离分别为 %.6f、%.6f mm；采样包含顶点与三角面中心，并非全局上界。'%(
                mesh['ipw_to_target']['max_mm'],mesh['target_to_ipw']['max_mm']),
            '- 体素间距 %.6f mm。超出一格邻域的残料 / 缺料：%.4f / %.4f mm³。'%(
                mesh['pitch_mm'],mesh['excess']['beyond_one_cell_mm3'],mesh['missing']['beyond_one_cell_mm3']),
            '- IPW 导出网格边界或非流形边 %d 条；三角缝最大高度 %.7f mm，未分类边 %d 条。未补网格。'%(
                mesh['ipw_boundary_or_nonmanifold_edges'],mesh['ipw_seams']['max_gap_height_mm'],mesh['ipw_seams']['unclassified_edges'])]
    if mesh.get('dense'):
        lines.append('- 加密面内抽样后两个方向各 %d / %d 点；最大差对应坐标 %s / %s mm。'%(
            mesh['ipw_to_target']['samples'],mesh['target_to_ipw']['samples'],
            mesh['ipw_to_target']['peak_xyz'],mesh['target_to_ipw']['peak_xyz']))
    if 'local_prism' in result:
        local=result['local_prism']
        lines+=['','### 六棱柱局部复核','', '局部射线 %d 条。圆柱刀无法完全铣出数学尖角。下表是测得的局部最大差，不是零残料证明。超长刃、小径刀只供模拟；未确认实物刀具刚性。'%local['samples'],'',
                '|区域|抽查数|最大差 mm|筛查限值 mm|','|---|---:|---:|---:|']
        labels={'slot_corners':'矩形盲腔尖角','hex_corners':'六角盲腔尖角','hex_floor':'六角腔底','hex_walls':'六角腔壁','slot_floor':'矩形腔底','slot_walls':'矩形腔壁','boss_walls':'侧凸台外壁','boss_ends':'侧凸台端面','stem':'底部凸台'}
        for k,v in local['regions'].items():lines.append('|%s|%d|%.6f|%.2f|'%(labels[k],v['count'],v['worst_mm'],v['screen_mm']))
    if 'ipw_topology' in mesh:
        topo=mesh['ipw_topology']
        lines.append('- IPW 连通表面 %d 个，含成对零体积薄片 %d 个。其余区域与目标实体数量一致时才可通过。'%(topo['regions'],topo['paired_sheets']))
    if holes:
        lines+=['','## 孔段抽查','',
                '识别 %d 个完整圆柱段，其中竖向 %d，侧向 %d。每段测深度 10%%、50%%、90%% 处各 32 根半径，另查中轴和 9 条孔端射线。孔端命中为 0 表示目标与 IPW 均未在测段内遇到孔底。不代替图纸计量。'%(
                    len(holes),len(plan['vertical_bores']),len(holes)-len(plan['vertical_bores'])),
                '','|圆柱段上端或入口 XYZ|轴向|直径 mm|段深 mm|半径差范围 mm|有效点|堵塞|孔端命中 / 不符 / 最大差 mm|',
                '|---|---|---:|---:|---:|---:|---|---|']
        for h in holes:
            lines.append('|%s|%s|%g|%g|%s 至 %s|%d|%s|%d / %d / %g|'%(
                h['entry'],[round(x,5) or 0 for x in h['axis']],h['diameter'],h['depth'],h['min_radial_mm'],h['max_radial_mm'],h['samples'],
                '是' if h['axis_blocked'] else '否',h['end_hits'],h['end_mismatches'],h['max_end_delta_mm']))
    if 'local_box' in result:
        box=result['local_box']
        labels=dict(side_floor='侧腔底面',side_walls='侧腔直壁',side_corners='侧腔圆角',boss_walls='凸台外壁',
                    boss_ends='凸台端面',open_passages='通孔贯通',bore_rims='两端孔壁',top='顶面',back='背面',outside='外轮廓')
        lines+=['','## 局部复核','', '共 %d 条射线。贯通项检查通道有无遮挡，其余按局部尺寸与两份网格的首个交点比较。'%box['samples'],
                '','|区域|条数|相对解析尺寸最大差 mm|两网格最大差 mm|','|---|---:|---:|---:|']
        for key,row in box['regions'].items():
            cells='贯通|贯通' if key=='open_passages' else '%.6f|%.6f'%(row['worst_abs_mm'],row['worst_design_to_ipw_mm'])
            lines.append('|%s|%d|%s|'%(labels[key],row['samples'],cells))
    lines+=['','## 使用边界','',
            '初筛阈值不是图纸公差。未证明实体夹持、实际刀具及刀柄可达性、机床行程、转台换向和整机无干涉。机床与刀具只用于离线模型验证。',
            '','- 输入 SHA-256：`'+result['input_sha256']+'`','- 候选 PRT SHA-256：`'+result['candidate_sha256']+'`','']
    return '\n'.join(lines)


def save(job):
    job=Path(job)
    data=[json.loads((job/(name+'.json')).read_text(encoding='utf8')) for name in ('build','check','summary')]
    with (job/'复核.md').open('x',encoding='utf8') as f:f.write(render(*data))


if __name__=='__main__':
    import sys
    save(sys.argv[1])
