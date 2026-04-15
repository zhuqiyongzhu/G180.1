import tkinter as tk
from tkinter import ttk
import os
from tkinter import filedialog
import json
from tkinter import messagebox
import threading
import logging
from PIL import Image, ImageTk
import sqlite3 
import sys
import os
from PIL import Image, ImageTk
import PIL._tkinter_finder  # 強制打包工具找到 Tkinter 接口
import tkinter.filedialog   # 確保所有 tkinter 組件被識別
# **********************************************
# <<< 單文件打包路徑適配方案 >>>

def get_base_dir():
    """
    獲取 EXE 所在的實際目錄。
    用於存放數據庫文件（.db），確保數據能永久保存。
    """
    if hasattr(sys, 'frozen'):
        # 如果是打包後的環境，sys.executable 指向 .exe 文件本身的路徑
        return os.path.dirname(os.path.realpath(sys.executable))
    # 如果是直接運行腳本的環境
    return os.path.dirname(os.path.realpath(__file__))

def get_resource_path(relative_path):
    """
    獲取資源文件的路徑。
    用於加載圖片（.ppm）和圖標（.ico），這些文件被打包在 EXE 內部。
    """
    if hasattr(sys, '_MEIPASS'):
        # PyInstaller 運行時會將內部文件解壓到這個臨時目錄
        return os.path.join(sys._MEIPASS, relative_path)
    # 平時運行腳本時，在當前目錄查找
    return os.path.join(get_base_dir(), relative_path)

# --- 1. 定義數據庫路徑 (確保在 EXE 旁邊，不會消失) ---
DATABASE_FILENAME = 'G180配置文件.db'
DATABASE_PATH = os.path.join(get_base_dir(), DATABASE_FILENAME)

# --- 2. 定義圖片和圖標路徑 (確保能從 EXE 內部讀取) ---
# 注意：請確保你的文件夾裡文件名叫 焊接点位图_v2.ppm 和 logo.ico
image_path = get_resource_path("焊接点位图_v2.ppm")
icon_path = get_resource_path("logo.ico")

# **********************************************


# 数据库辅助函数
# 声明一个全局变量用于标记是否已初始化
_db_initialized = False

def _initialize_db():
    """检查数据库文件是否存在，如果不存在则创建并建立所需的表结构"""
    global _db_initialized
    if _db_initialized:
        return # 如果已初始化，则跳过
        
    conn = None
    try:
        # 尝试使用完整的绝对路径连接数据库
        conn = sqlite3.connect(DATABASE_PATH)
        cursor = conn.cursor()
        
        # 1. 创建 ConfigGroups 表 (主表)
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS ConfigGroups (
                id INTEGER PRIMARY KEY NOT NULL,
                name TEXT,
                deviceType TEXT,
                weldPosition TEXT,
                weldDirection TEXT,
                weldPathType TEXT,
                UNIQUE(id)
            );
        ''')
        
        # 2. 创建 ConfigDetails 表 (详情表)
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS ConfigDetails (
                group_id INTEGER PRIMARY KEY NOT NULL,
                info_json TEXT,
                param_group_json TEXT,
                FOREIGN KEY (group_id) REFERENCES ConfigGroups (id) ON DELETE CASCADE
            );
        ''')
        conn.commit()
        logging.info("数据库初始化成功，表结构已确保存在。")
        _db_initialized = True # 标记为已初始化

    except sqlite3.Error as e:
        logging.error(f"数据库初始化失败: {e}")
    finally:
        if conn:
            conn.close()


def _get_db_connection():
    """建立并返回数据库连接，并确保在连接前进行初始化。"""
    
    # 核心修改：在建立连接前，确保表结构已创建
    _initialize_db() 
    
    # check_same_thread=False 允许在多个线程中安全访问
    # 使用完整的绝对路径连接数据库
    return sqlite3.connect(DATABASE_PATH, check_same_thread=False)

def _delete_single_item_from_db(item_id):
    """从数据库中删除一个配置组及其详情。"""
    conn = _get_db_connection()
    cursor = conn.cursor()
    try:
        # 删除 ConfigGroups 中的记录
        cursor.execute("DELETE FROM ConfigGroups WHERE id=?", (item_id,))
        # ConfigDetails 中的记录会通过 FOREIGN KEY CASCADE ON DELETE 自动删除
        
        conn.commit()
        logging.info(f"成功从数据库删除配置组 ID: {item_id}")
        return True
    except sqlite3.Error as e:
        logging.error(f"SQLite 删除配置组失败 (ID: {item_id}): {e}")
        messagebox.showerror("数据库错误", f"删除配置组失败：{e}")
        conn.rollback()
        return False
    finally:
        if conn:
            conn.close()

def _save_single_item_to_db(config_item):
    """保存单个配置组到 SQLite 数据库 (执行 UPDATE 或 INSERT)"""
    conn = _get_db_connection()
    cursor = conn.cursor()
    
    # 修正 1：ID 转换安全检查
    try:
        item_id = int(config_item['id']) 
    except ValueError:
        logging.error(f"参数ID '{config_item['id']}' 无法转换为整数。")
        messagebox.showerror("数据输入错误", "保存失败：参数ID必须是纯数字！")
        if conn: conn.close()
        return False
    
    name = config_item['name']
    info = config_item['info']
    param_group = config_item['param_group']
    circle_params = config_item['circle_params'] 
    
    # 将复杂的字典转换为 JSON 字符串以便存储
    try:
        info_json = json.dumps(info, ensure_ascii=False)
    except TypeError as e:
        logging.error(f"info 数据 JSON 编码失败: {e}，原始数据: {info}")
        info_json = "{}" # 失败时使用空 JSON 字符串
    
    # 将所有配置参数 (param_group + circle_params) 打包为 JSON 字符串
    full_params = {
        "param_group": param_group,
        "circle_params": circle_params
    }
    try:
        param_group_json = json.dumps(full_params, ensure_ascii=False)
    except TypeError as e:
        logging.error(f"param_group 数据 JSON 编码失败: {e}，原始数据: {full_params}")
        param_group_json = "{}" # 失败时使用空 JSON 字符串

    try:
        # 1. 检查记录是否存在
        cursor.execute("SELECT 1 FROM ConfigGroups WHERE id = ?", (item_id,))
        exists = cursor.fetchone()
        
        # 定义 ConfigGroups 的字段值 (TEXT, TEXT, TEXT, TEXT, TEXT, INTEGER) - 用于 UPDATE
        # 顺序: name, deviceType, weldPosition, weldDirection, weldPathType, id
        update_group_data = (
            str(name), 
            str(info.get('deviceType', '')),
            str(info.get('weldPosition', '')),
            str(info.get('weldDirection', '')),
            str(info.get('weldPathType', '')),
            item_id
        )
        
        # 详情信息（用于 ConfigDetails 表）
        # 顺序: info_json, param_group_json, group_id
        details_data = (
            str(info_json), 
            str(param_group_json), 
            item_id
        )

        if exists:
            # 存在则更新 ConfigGroups (顺序: name, type, pos, dir, path, id)
            cursor.execute('''
                UPDATE ConfigGroups SET name=?, deviceType=?, weldPosition=?, 
                weldDirection=?, weldPathType=? WHERE id=?
            ''', update_group_data)
            
            # 更新 ConfigDetails (顺序: info_json, param_group_json, group_id)
            cursor.execute('''
                UPDATE ConfigDetails SET info_json=?, param_group_json=? WHERE group_id=?
            ''', details_data)
            
            logging.info(f"成功更新配置组 ID: {item_id}")
        else:
            # <<< 关键修正区域：确保 INSERT 的值顺序与 SQL 字段 (id, name, deviceType...) 一致 >>>
            insert_group_data = (
                item_id, # 必须是第一个值，对应 SQL 的 id (INTEGER)
                str(name), 
                str(info.get('deviceType', '')),
                str(info.get('weldPosition', '')),
                str(info.get('weldDirection', '')),
                str(info.get('weldPathType', ''))
            )
            
            # 不存在则插入 ConfigGroups
            cursor.execute('''
                INSERT INTO ConfigGroups (id, name, deviceType, weldPosition, weldDirection, weldPathType) 
                VALUES (?, ?, ?, ?, ?, ?)
            ''', insert_group_data)
            
            # 插入 ConfigDetails (顺序: group_id, info_json, param_group_json)
            insert_details_data = (item_id, str(info_json), str(param_group_json))
            cursor.execute('''
                INSERT INTO ConfigDetails (group_id, info_json, param_group_json)
                VALUES (?, ?, ?)
            ''', insert_details_data) 
            
            logging.info(f"成功插入新配置组 ID: {item_id}")

        conn.commit()
        return True

    except sqlite3.Error as e:
        logging.error(f"SQLite 保存配置组失败: {e}")
        # messagebox.showerror("数据库错误", f"保存配置组失败：{e}")
        conn.rollback()
        return False
    except Exception as e:
        logging.error(f"处理配置组数据时发生意外错误: {e}")
        conn.rollback()
        return False
    finally:
        if conn:
            conn.close()

# 数据验证函数
def format_value(value, is_integer=False, max_decimal=1):
    try:
        # 尝试转换为浮点数
        val = float(value)
        # 如果是整数类型或者值刚好是整数
        if is_integer or val == int(val):
            return int(val)
        # 否则保留指定小数位数
        if max_decimal >= 0:
            val = round(val, max_decimal)
        return val
    except ValueError:
        # 无法转换时返回默认值 0
        return 0

# 解析输入 (适用于圈号或焊接点)
def parse_input(input_str, max_range):
    items = []
    if not input_str:
        return items
    parts = input_str.replace(" ", "").split(",")
    for part in parts:
        try:
            if "-" in part:
                start, end = map(int, part.split("-"))
                items.extend(range(max(1, start), min(max_range + 1, end + 1)))
            else:
                num = int(int(part))
                if 1 <= num <= max_range:
                    items.append(num)
        except ValueError:
            messagebox.showerror("错误", f"无效的输入 '{part}'")
            return []
    return list(set(items))  # 去重

# 全局批量填写函数 - 已修改，用于完整复制和覆盖
def apply_batch(source_circle_num):
    # Get the batch values from the source circle
    source_batch_values = {param: globals()[f"circle{source_circle_num}_batch_{param}_var"].get() for param in seg_params}

    circle_input = globals()[f"circle{source_circle_num}_circle_select_var"].get()
    selected_circles = parse_input(circle_input, 10)
    if not selected_circles:
        messagebox.showerror("错误", f"第{source_circle_num}圈：请输入有效的目标圈号 (1-10, 例如 1 或 1-5 或 1,3,5)")
        return
    
    # 增加确认弹窗
    if not messagebox.askyesno("确认批量复制", f"您确定要将第 {source_circle_num} 圈的所有参数，完全覆盖到目标圈号 {selected_circles} 吗？\n\n此操作不可撤销，请谨慎确认。"):
        messagebox.showinfo("操作取消", "批量复制操作已取消。")
        return
    
    total_points_affected = 0
    for target_circle_num in selected_circles:
        # <<< 复制圈参数：swingMode, postWeld_moveDir, postWeld_moveDist, arcStart_enable, arcEnd_enable >>>
        globals()[f"circle{target_circle_num}_swingMode_var"].set(globals()[f"circle{source_circle_num}_swingMode_var"].get())
        globals()[f"circle{target_circle_num}_postWeld_moveDir_var"].set(globals()[f"circle{source_circle_num}_postWeld_moveDir_var"].get())
        globals()[f"circle{target_circle_num}_postWeld_moveDist_var"].set(globals()[f"circle{source_circle_num}_postWeld_moveDist_var"].get())
        globals()[f"circle{target_circle_num}_arcStart_enable_var"].set(globals()[f"circle{source_circle_num}_arcStart_enable_var"].get())
        globals()[f"circle{target_circle_num}_arcEnd_enable_var"].set(globals()[f"circle{source_circle_num}_arcEnd_enable_var"].get()) 
        # <<< 圈参数复制结束 >>>

        # 复制批量参数
        for param, value in source_batch_values.items():
            globals()[f"circle{target_circle_num}_batch_{param}_var"].set(value)
        
        # 复制并覆盖所有点的参数
        for seg in range(1, 19):
            for param in seg_params:
                source_value = globals()[f"circle{source_circle_num}_seg{seg}_{param}_var"].get()
                globals()[f"circle{target_circle_num}_seg{seg}_{param}_var"].set(source_value)
        
        # 复制起始和结束点参数
        for seg_type in ["segStart", "segStop"]:
            for param in seg_params:
                source_value = globals()[f"circle{source_circle_num}_{seg_type}_{param}_var"].get()
                globals()[f"circle{target_circle_num}_{seg_type}_{param}_var"].set(source_value)
        
        total_points_affected += 18
        
    messagebox.showinfo("成功", f"已将第{source_circle_num}圈所有参数批量填写完成，影响 {len(selected_circles)} 个圈，共 {total_points_affected} 个点")

# 批量填写函数 (针对单圈内的焊接点)
# ✅ 修改批量填写函数：只填写非零栏位

def apply_batch_per_circle(circle_num):
    seg_input = globals()[f"circle{circle_num}_seg_select_var"].get()
    selected_segs = parse_input(seg_input, 18)
    if not selected_segs:
        messagebox.showerror("错误", f"第{circle_num}圈：请输入有效的焊接点 (1-18, 例如 1 或 1-5 或 1,3,5)")
        return

    # 增加确认弹窗
    if not messagebox.askyesno("确认批量填写", f"您确定要将第 {circle_num} 圈的批量参数，填写到目标焊接点 {selected_segs} 吗？\n(只会填写值不为 0 的栏位)"):
        messagebox.showinfo("操作取消", "批量填写操作已取消。")
        return

    values = [globals()[f"circle{circle_num}_batch_{param}_var"].get() for param in seg_params]

    for seg in selected_segs:
        for idx, param in enumerate(seg_params):
            val = str(values[idx]).strip()
            if val not in ["", "0", "0.0"]:  # 跳过空值或0
                globals()[f"circle{circle_num}_seg{seg}_{param}_var"].set(val)

    messagebox.showinfo("成功", f"第{circle_num}圈：批量填写完成，仅更新非0栏位，影响 {len(selected_segs)} 个点")

# 获取参数信息
def get_info_data():
    data = {}
    for field_key, _ in info_fields:
        data[field_key] = globals()[f"{field_key}_var"].get()
    return data

# 更新进度条和状态标签
def update_status_and_progress(status_text, progress_value):
    status_label.config(text=status_text)
    progress_bar['value'] = progress_value
    root.update_idletasks()

# 核心文件写入逻辑，在新线程中运行
def _save_config_threaded(source_data, save_path):
    try:
        if source_data:
            param_data = source_data["param_group"]
            circle_data = source_data["circle_params"]
        else:
            # 动态收集 ParamGroup 数据
            param_data = {}
            for key in key_map.keys():
                try:
                    param_data[key] = globals()[f"{key}_var"].get() 
                except KeyError:
                    logging.warning(f"无法获取 ParamGroup 键: {key} 的值，可能变量未创建。")
                    continue

            try:
                total_circles_to_save = int(param_data["totalCircle"])
            except ValueError:
                messagebox.showerror("错误", "请输入有效的总圈数 (1-10)")
                update_status_and_progress("操作失败", 0)
                return
                
            if not 1 <= total_circles_to_save <= 10:
                messagebox.showerror("错误", "请输入有效的总圈数 (1-10)")
                update_status_and_progress("操作失败", 0)
                return

            # 收集每个圈的参数
            circle_data = {}
            for i in range(1, total_circles_to_save + 1):
                circle_data[f"circle{i}"] = {
                    "swingMode": globals()[f"circle{i}_swingMode_var"].get(),
                    "postWeld_moveDir": globals()[f"circle{i}_postWeld_moveDir_var"].get(), 
                    "postWeld_moveDist": globals()[f"circle{i}_postWeld_moveDist_var"].get(), 
                    "arcStart_enable": globals()[f"circle{i}_arcStart_enable_var"].get(), 
                    "arcEnd_enable": globals()[f"circle{i}_arcEnd_enable_var"].get(), 
                    "segs": {str(j): [globals()[f"circle{i}_seg{j}_{param}_var"].get() for param in seg_params] for j in range(1, 19)},
                    "segStart": [globals()[f"circle{i}_segStart_{param}_var"].get() for param in seg_params],
                    "segStop": [globals()[f"circle{i}_segStop_{param}_var"].get() for param in seg_params]
                }

        update_status_and_progress("正在写入INI文件...", 30)

        # 写入 [ParamGroup] 部分
        ini_content = "[ParamGroup]\n"
        max_key_len = max(len(key) for key in param_data.keys())
        for key, value in param_data.items():
            # 确定是否为整数 (这里只对部分长度/时间/距离参数强制为整数)
            is_int = key.endswith("Len") or key.endswith("Ms") or key == "totalCircle" or key.endswith("Speed") or key.endswith("Dist") or key.endswith("enable")
            formatted_value = format_value(value, is_integer=is_int)
            padding = " " * (max_key_len - len(key) + 10)
            ini_content += f"{key}={formatted_value}{padding};{key_map.get(key, key).replace('_', ' ').title()}\n"
        ini_content += "\n"

        total_circles_to_save = int(param_data["totalCircle"])
        total_segments = total_circles_to_save * 19

        # 写入每个圈的参数
        for i in range(1, total_circles_to_save + 1):
            ini_content += f"; ---------------------------- 【第{i}圈段信息】 --------------------------------\n"
            
            # 写入 swingMode
            swing_mode_value = format_value(circle_data[f'circle{i}']['swingMode'], is_integer=True)
            ini_content += f"circle{i}_swingMode={swing_mode_value}{' ' * 10};摆动模式（1表示直摆模式，2表示角摆模式）\n"

            # 写入 postWeld_moveDir
            move_dir_value = format_value(circle_data[f'circle{i}']['postWeld_moveDir'], is_integer=True)
            ini_content += f"circle{i}_postWeld_moveDir={move_dir_value}{' ' * 4};第{i}圈焊枪移动方向（0=左移，1=右移）\n"
            
            # 写入 postWeld_moveDist
            move_dist_value = format_value(circle_data[f'circle{i}']['postWeld_moveDist'], is_integer=True) 
            ini_content += f"circle{i}_postWeld_moveDist={move_dist_value}{' ' * 4};第{i}圈焊枪左右移距离（取值1~20）\n"

            # 写入 arcStart_enable
            arc_start_enable_value = format_value(circle_data[f'circle{i}']['arcStart_enable'], is_integer=True) 
            ini_content += f"circle{i}_arcStart_enable={arc_start_enable_value}{' ' * 4};热起弧开关标志位（0=关闭，1=开启）\n"

            # 写入 arcEnd_enable (填弧坑开关) 
            arc_end_enable_value = format_value(circle_data[f'circle{i}']['arcEnd_enable'], is_integer=True) 
            ini_content += f"circle{i}_arcEnd_enable={arc_end_enable_value}{' ' * 4};填弧坑开关标志位（0=关闭，1=开启）\n"
            # 写入 arcEnd_enable 结束

            ini_content += "\n"
            
            # 写入每个段的参数 (1-18)
            for j in range(1, 19):
                seg_key = f"circle{i}_seg{j}"
                # 格式化段参数值
                values = [
                    format_value(v, is_integer=idx in [0, 1, 5], max_decimal=1 if idx in [2, 6, 7] else 0) 
                    for idx, v in enumerate(circle_data[f"circle{i}"]["segs"][str(j)])
                ]
                # 计算最大键长度以对齐注释
                max_seg_key_len = max(len(f"{seg_key}_{param}") for param in seg_params)
                padding = " " * (max_seg_key_len - len(f"{seg_key}_weldSpeed") + 10)
                
                ini_content += f"; -------------------------- {seg_key} 焊接参数 --------------------------\n"
                ini_content += f"{seg_key}_weldSpeed={values[0]}{padding};小车速度（单位mm/min，不可以有小数点）\n"
                ini_content += f"{seg_key}_swingSpeed={values[1]}{padding};摆速（档位 1~10）\n"
                ini_content += f"{seg_key}_swingWidth={values[2]}{padding};摆宽（单位mm，可带1位小数）\n"
                ini_content += f"{seg_key}_swingLeftDelay={values[3]}{padding};左摆时间（单位ms）\n"
                ini_content += f"{seg_key}_swingRightDelay={values[4]}{padding};右摆时间（单位ms）\n"
                ini_content += f"{seg_key}_weldChannel={values[5]}{padding};通道号（0~99）\n"
                ini_content += f"{seg_key}_weldVoltage={values[6]}{padding};微调电压（单位V，可带1位小数点）\n"
                ini_content += f"{seg_key}_weldFeedSpeed={values[7]}{padding};送丝速度（单位m/min，可带1位小数）\n"
                ini_content += f"{seg_key}_weldDynamicFeature={values[8]}{padding};动态特性\n"
                ini_content += "\n"
                
                progress = ((i-1) * 19 + j) / total_segments * 90 + 10
                update_status_and_progress(f"正在写入第{i}圈点{j}...", progress)

            # 写入 segStart 和 segStop
            segStart_values = [
                format_value(v, is_integer=idx in [0, 1, 5], max_decimal=1 if idx in [2, 6, 7] else 0) 
                for idx, v in enumerate(circle_data[f"circle{i}"]["segStart"])
            ]
            segStop_values = [
                format_value(v, is_integer=idx in [0, 1, 5], max_decimal=1 if idx in [2, 6, 7] else 0) 
                for idx, v in enumerate(circle_data[f"circle{i}"]["segStop"])
            ]
            
            seg_types = ["segStart", "segStop"]
            for seg_type, values in zip(seg_types, [segStart_values, segStop_values]):
                ini_content += f"; -------------------------- circle{i}_{seg_type} 焊接参数 --------------------------\n"
                for idx, param in enumerate(seg_params):
                    padding = " " * (max_seg_key_len - len(f"circle{i}_{seg_type}_{param}") + 10)
                    ini_content += f"circle{i}_{seg_type}_{param}={values[idx]}{padding};{param_map.get(param, param).replace('_', ' ').title()}\n"
                ini_content += "\n"
        
        with open(save_path, "w", encoding="utf-8") as f:
            f.write(ini_content)

        messagebox.showinfo("成功", f"INI 文件已生成：{os.path.basename(save_path)}")
        update_status_and_progress("INI 文件已成功生成！", 100)
    except Exception as e:
        messagebox.showerror("错误", f"保存文件失败：{e}")
        update_status_and_progress("操作失败", 0)

# Save configuration (starts a thread)
def save_config(source_data=None):
    if source_data:
        # 如果是从参数库中导出 (source_data 不为空)
        param_id = source_data.get("id", "unknown")
        # 根据您的要求：默认文件名格式为 [参数ID]_config_group.ini
        default_filename = f"{param_id}_config_180_group.ini"
    else:
        # 如果是当前界面保存 (source_data 为空)
        default_filename = "config_180_group.ini"

    save_path = filedialog.asksaveasfilename(defaultextension=".ini", initialfile=default_filename, filetypes=[("INI files", "*.ini")])
    if save_path:
        update_status_and_progress("正在生成配置文件...", 10)
        thread = threading.Thread(target=_save_config_threaded, args=(source_data, save_path)) 
        thread.daemon = True
        thread.start()
    else:
        messagebox.showinfo("提示", "保存已取消")
        update_status_and_progress("操作已取消", 0)

# 从 SQLite 数据库加载参数库
def _load_parameter_library():
    """从 SQLite 数据库加载整个参数库，并在全局变量 parameter_library 中存储"""
    global parameter_library
    parameter_library = []
    conn = None
    try:
        conn = _get_db_connection() # 这一步会先强制调用 _initialize_db()
        cursor = conn.cursor()
        
        # 联合查询 ConfigGroups 和 ConfigDetails 表
        cursor.execute('''
            SELECT 
                T1.id, T1.name, T2.info_json, T2.param_group_json 
            FROM ConfigGroups T1
            JOIN ConfigDetails T2 ON T1.id = T2.group_id
            ORDER BY T1.id
        ''')
        
        rows = cursor.fetchall()
        
        for row in rows:
            item_id, name, info_json, full_params_json = row
            
            # 从 JSON 字符串解析回 Python 字典
            info = json.loads(info_json) if info_json else {}
            full_params = json.loads(full_params_json) if full_params_json else {}
            
            # 从 full_params 中分离 param_group 和 circle_params
            param_group = full_params.get("param_group", {})
            circle_params = full_params.get("circle_params", {})
            
            parameter_library.append({
                "id": str(item_id),
                "name": name,
                "info": info,
                "param_group": param_group,
                "circle_params": circle_params
            })
        
        logging.info(f"成功从 SQLite 加载 {len(parameter_library)} 条参数记录。")
        update_status_and_progress(f"参数库加载成功 ({len(parameter_library)} 条记录)", 100)
        return True

    except sqlite3.OperationalError as e:
        # 捕获 no such table: ConfigGroups 错误（理论上不会再出现）
        logging.error(f"SQLite 加载参数库失败: {e}")
        parameter_library = [] 
        return False
    except Exception as e:
        logging.error(f"参数库数据解析失败: {e}")
        # messagebox.showerror("数据解析错误", f"加载参数库数据失败：{e}\n数据结构可能与预期不符。")
        parameter_library = []
        return False
    finally:
        if conn:
            conn.close()

# Parameter library functions
def save_or_update_library():
    update_status_and_progress("正在保存参数到库...", 20)
    logging.debug("Starting save_or_update_library")

    param_id = library_id_var.get()
    param_name = library_name_var.get()
    if not param_id or not param_name:
        messagebox.showerror("错误", "参数ID和参数名称不能为空")
        update_status_and_progress("操作失败", 0)
        logging.error("Parameter ID or name is empty")
        return
    
    # Get parameter info
    info_data = get_info_data()
    if info_data is None:
        update_status_and_progress("操作失败", 0)
        logging.error("Invalid info_data")
        return

    # Validate total circles
    try:
        total_circles_to_save = int(totalCircle_var.get())
        if not 1 <= total_circles_to_save <= 10:
            messagebox.showerror("错误", "总圈数必须在 1-10 之间")
            update_status_and_progress("操作失败", 0)
            logging.error("Invalid totalCircle value")
            return
    except ValueError:
        messagebox.showerror("错误", "总圈数必须是有效数字")
        update_status_and_progress("操作失败", 0)
        logging.error("totalCircle is not a valid number")
        return

    # Get parameter group data
    param_group_data = {
        key: globals()[f"{key}_var"].get() for key in key_map.keys()
    }
    
    # Get circle parameters
    circle_params_to_save = {}
    for i in range(1, total_circles_to_save + 1):
        circle_params_to_save[f"circle{i}"] = {
            "swingMode": globals()[f"circle{i}_swingMode_var"].get(),
            "postWeld_moveDir": globals()[f"circle{i}_postWeld_moveDir_var"].get(), 
            "postWeld_moveDist": globals()[f"circle{i}_postWeld_moveDist_var"].get(), 
            "arcStart_enable": globals()[f"circle{i}_arcStart_enable_var"].get(),
            "arcEnd_enable": globals()[f"circle{i}_arcEnd_enable_var"].get(), 
            "segs": {str(j): [globals()[f"circle{i}_seg{j}_{param}_var"].get() for param in seg_params] for j in range(1, 19)},
            "segStart": [globals()[f"circle{i}_segStart_{param}_var"].get() for param in seg_params],
            "segStop": [globals()[f"circle{i}_segStop_{param}_var"].get() for param in seg_params]
        }

    # Create new entry
    new_entry = {
        "id": param_id,
        "name": param_name,
        "info": info_data,
        "param_group": param_group_data,
        "circle_params": circle_params_to_save
    }
    
    # Check if updating an existing entry
    is_updated = False
    update_index = None
    for i, item in enumerate(parameter_library):
        if item.get("id") == param_id:
            # 弹窗确认
            if not messagebox.askyesno("确认更新", f"参数ID '{param_id}' 已存在 ('{item.get('name')}').\n您确定要用当前界面的参数更新它吗？"):
                update_status_and_progress("操作已取消", 0)
                logging.info("Update cancelled by user")
                return
            is_updated = True
            update_index = i
            break
    
    # Update or add the entry to memory
    if is_updated and update_index is not None:
        parameter_library[update_index] = new_entry
        message_text = f"参数 {param_id} - {param_name} 已更新"
    else:
        parameter_library.append(new_entry)
        message_text = f"新参数 {param_id} - {param_name} 已添加到库，共保存了 {total_circles_to_save} 圈参数"
    
    # 核心修改：保存到 SQLite 数据库
    if _save_single_item_to_db(new_entry):
        # Update Treeview display only if DB save was successful
        update_library_listbox()
        messagebox.showinfo("成功", message_text)
        update_status_and_progress("参数已保存！", 100)
    else:
        # 如果数据库保存失败，回滚内存中的修改 (如果添加了新项)
        if not is_updated and update_index is None and parameter_library and parameter_library[-1] == new_entry:
             # 如果是插入的新项，并且数据库保存失败，从内存中移除
             parameter_library.pop()
             messagebox.showerror("数据库错误", "保存到数据库失败，请检查日志。")
        else:
            # 如果是更新，则不进行操作，依赖 _save_single_item_to_db 的 messagebox
             logging.warning("数据库保存失败，内存中的项未被移除/回滚。")
        
        update_status_and_progress("数据库保存失败", 0)

def delete_from_library():
    selected_items = library_treeview.selection()
    if not selected_items:
        messagebox.showerror("错误", "请选择要删除的参数")
        return
    
    # 增加确认弹窗
    if not messagebox.askyesno("确认删除", f"您确定要永久删除选中的 {len(selected_items)} 个参数吗？\n\n此操作不可撤销！"):
        messagebox.showinfo("操作取消", "删除操作已取消。")
        return
        
    # 批量删除
    indices_to_delete = sorted([library_treeview.index(item_id) for item_id in selected_items], reverse=True)
    
    deleted_count = 0
    for index in indices_to_delete:
        item_to_delete = parameter_library[index]
        # 确保 item_id 是字符串，以便在 _delete_single_item_from_db 中转换为整数
        item_id_str = item_to_delete.get("id")
        try:
            item_id = int(item_id_str)
        except (ValueError, TypeError):
            messagebox.showerror("错误", f"无效的参数ID：{item_id_str}，无法删除。")
            continue

        # 核心修改：先从数据库删除
        if _delete_single_item_from_db(item_id):
            del parameter_library[index] # 数据库删除成功后，再从内存中删除
            deleted_count += 1
    
    if deleted_count > 0:
        update_library_listbox()
        messagebox.showinfo("成功", f"已删除 {deleted_count} 个参数")
        update_status_and_progress("参数已删除！", 100)
    else:
        update_status_and_progress("参数删除失败", 0)

def move_up_in_library():
    selected_items = library_treeview.selection()
    if not selected_items:
        return
    item_id = selected_items[0]
    index = library_treeview.index(item_id)
    if index > 0:
        # 注意：此处移动仅更新内存和 UI，不修改数据库中的 ID
        parameter_library[index], parameter_library[index-1] = parameter_library[index-1], parameter_library[index]
        update_library_listbox()
        library_treeview.selection_set(library_treeview.get_children()[index-1])
        update_status_and_progress("已上移选中的参数", 100)

def move_down_in_library():
    selected_items = library_treeview.selection()
    if not selected_items:
        return
    item_id = selected_items[0]
    index = library_treeview.index(item_id)
    if index < len(parameter_library) - 1:
        # 注意：此处移动仅更新内存和 UI，不修改数据库中的 ID
        parameter_library[index], parameter_library[index+1] = parameter_library[index+1], parameter_library[index]
        update_library_listbox()
        library_treeview.selection_set(library_treeview.get_children()[index+1])
        update_status_and_progress("已下移选中的参数", 100)

def edit_from_library():
    update_status_and_progress("正在加载参数...", 20)
    selected_items = library_treeview.selection()
    if not selected_items:
        messagebox.showerror("错误", "请选择要编辑的参数")
        update_status_and_progress("操作失败", 0)
        return
    
    item_id = selected_items[0]
    selected_index = library_treeview.index(item_id)
    if selected_index >= len(parameter_library):
        messagebox.showerror("错误", f"无效的索引：{selected_index}")
        update_status_and_progress("操作失败", 0)
        return
    
    selected_entry = parameter_library[selected_index]
    
    # Load ID and name
    library_id_var.set(selected_entry.get("id", ""))
    library_name_var.set(selected_entry.get("name", ""))
    
    # Switch to "Parameter Info" tab and load data
    notebook.select(0)
    info_data = selected_entry.get("info", {})
    for field_key, _ in info_fields:
        globals()[f"{field_key}_var"].set(info_data.get(field_key, ""))

    # Switch to "Parameter Group" tab and load data
    notebook.select(1)
    param_group_data = selected_entry.get("param_group", {})
    for key in key_map.keys():
        globals()[f"{key}_var"].set(param_group_data.get(key, ""))

    # Get total circles
    try:
        total_circles_to_load = int(param_group_data.get("totalCircle", 1))
        if not 1 <= total_circles_to_load <= 10:
            total_circles_to_load = 1
    except ValueError:
        total_circles_to_load = 1

    # Switch to the first circle tab and load data
    notebook.select(2)
    for i in range(1, 11):
        if i <= total_circles_to_load and f"circle{i}" in selected_entry.get("circle_params", {}):
            circle_data = selected_entry["circle_params"][f"circle{i}"]
            
            # Load circle-specific parameters
            globals()[f"circle{i}_swingMode_var"].set(circle_data.get("swingMode", "1"))
            globals()[f"circle{i}_postWeld_moveDir_var"].set(circle_data.get("postWeld_moveDir", "0")) 
            globals()[f"circle{i}_postWeld_moveDist_var"].set(circle_data.get("postWeld_moveDist", "10")) 
            globals()[f"circle{i}_arcStart_enable_var"].set(circle_data.get("arcStart_enable", "1"))
            globals()[f"circle{i}_arcEnd_enable_var"].set(circle_data.get("arcEnd_enable", "1")) 
            
            # Load segment parameters (1-18)
            for j in range(1, 19):
                seg_data = circle_data.get("segs", {}).get(str(j), [str(defaults[idx]) for idx in range(len(seg_params))])
                for idx, param in enumerate(seg_params):
                    globals()[f"circle{i}_seg{j}_{param}_var"].set(seg_data[idx] if idx < len(seg_data) else str(defaults[idx]))
            
            # Load segStart/segStop parameters
            for idx, param in enumerate(seg_params):
                globals()[f"circle{i}_segStart_{param}_var"].set(circle_data.get("segStart", [str(defaults[idx]) for idx in range(len(seg_params))])[idx])
                globals()[f"circle{i}_segStop_{param}_var"].set(circle_data.get("segStop", [str(defaults[idx]) for idx in range(len(seg_params))])[idx])
        else:
            # Load default values for unused circles
            globals()[f"circle{i}_swingMode_var"].set("1")
            globals()[f"circle{i}_postWeld_moveDir_var"].set("0") 
            globals()[f"circle{i}_postWeld_moveDist_var"].set("10") 
            globals()[f"circle{i}_arcStart_enable_var"].set("1") 
            globals()[f"circle{i}_arcEnd_enable_var"].set("1") 
            for j in range(1, 19):
                for idx, param in enumerate(seg_params):
                    globals()[f"circle{i}_seg{j}_{param}_var"].set(str(defaults[idx]))
            for idx, param in enumerate(seg_params):
                globals()[f"circle{i}_segStart_{param}_var"].set(str(defaults[idx]))
                globals()[f"circle{i}_segStop_{param}_var"].set(str(defaults[idx]))

    messagebox.showinfo("成功", f"已将库参数 '{selected_entry['name']}' 加载到主界面，可以开始编辑了。")
    update_status_and_progress("参数已加载到主界面！", 100)

def load_library():
    """重新从 SQLite 数据库加载参数库 (取代原 JSON 加载，确保使用最新数据库数据)"""
    update_status_and_progress("正在从数据库重新加载参数库...", 20)
    
    if _load_parameter_library(): # 调用数据库加载函数
        update_library_listbox()
        messagebox.showinfo("成功", "参数库已从数据库重新加载")
        update_status_and_progress("参数库已从数据库重新加载！", 100)
    else:
        # 使用 DATABASE_FILENAME 而不是 DATABASE_PATH 来显示给用户
        db_name = os.path.basename(DATABASE_PATH)
        # 不再强制弹出警告，避免烦扰用户
        logging.warning(f"参数库 ({db_name}) 加载失败或为空，以空库启动。")
        messagebox.showerror("错误", f"从数据库加载参数库失败。请检查 {db_name} 文件是否存在。")
        update_status_and_progress("加载失败", 0)
        
def load_library_from_json():
    """从 JSON 文件导入参数，并将其写入到 SQLite 数据库中。"""
    update_status_and_progress("正在导入 JSON 文件...", 20)
    
    file_path = filedialog.askopenfilename(filetypes=[("JSON files", "*.json")])
    if not file_path:
        update_status_and_progress("导入已取消", 0)
        return

    # 增加确认弹窗
    if not messagebox.askyesno("确认导入 JSON 备份", 
                               f"您确定要从文件:\n{os.path.basename(file_path)}\n导入参数吗？\n\n注意：导入的参数会覆盖数据库中具有相同【ID号】的现有参数！"):
        messagebox.showinfo("操作取消", "JSON 导入操作已取消。")
        update_status_and_progress("导入已取消", 0)
        return

    try:
        with open(file_path, "r", encoding="utf-8") as f:
            json_data = json.load(f)

        if not isinstance(json_data, list):
            messagebox.showerror("错误", "JSON 文件格式不正确，预期是一个列表。")
            update_status_and_progress("导入失败", 0)
            return

        total_imported = 0
        failed_imports = 0
        
        # 逐条将 JSON 中的数据写入/更新到数据库
        for i, item in enumerate(json_data):
            # 确保 ID 是字符串，并尝试转换为整数
            if 'id' not in item or not str(item['id']).isdigit():
                logging.warning(f"JSON 导入跳过无效项：ID缺失或非数字 (index: {i})")
                failed_imports += 1
                continue
            
            # _save_single_item_to_db 会处理插入或更新
            if _save_single_item_to_db(item):
                total_imported += 1
            else:
                failed_imports += 1
            
            update_status_and_progress(f"正在处理第 {i+1} 条参数...", (i+1) / len(json_data) * 80 + 20)

        # 导入完成后，重新从数据库加载内存中的参数库
        if _load_parameter_library():
            update_library_listbox()
            messagebox.showinfo("导入成功", f"成功导入 {total_imported} 条参数到数据库。\n（{failed_imports} 条参数失败或被跳过）")
            update_status_and_progress("JSON 导入完成！", 100)
        else:
            messagebox.showerror("导入失败", "JSON 数据已写入数据库，但重新加载参数库时发生错误。")
            update_status_and_progress("加载失败", 0)

    except FileNotFoundError:
        messagebox.showerror("错误", "文件未找到。")
        update_status_and_progress("导入失败", 0)
    except json.JSONDecodeError:
        messagebox.showerror("错误", "JSON 文件内容格式错误，请检查文件是否损坏。")
        update_status_and_progress("导入失败", 0)
    except Exception as e:
        messagebox.showerror("错误", f"导入过程中发生意外错误：{e}")
        update_status_and_progress("导入失败", 0)
        
def save_library():
    """将参数库导出为 JSON 文件 (作为备份功能，数据持久化已由 SQLite 完成)"""
    update_status_and_progress("正在导出参数库备份...", 20)
    save_path = filedialog.asksaveasfilename(defaultextension=".json", initialfile="parameter_library_backup.json", filetypes=[("JSON files", "*.json")])
    if save_path:
        try:
            # 使用内存中的 parameter_library (它应该与数据库同步)
            with open(save_path, "w", encoding="utf-8") as f:
                json.dump(parameter_library, f, indent=4, ensure_ascii=False)
            messagebox.showinfo("成功", f"参数库已备份到 {os.path.basename(save_path)}")
            update_status_and_progress("参数库已成功备份！", 100)
        except Exception as e:
            messagebox.showerror("错误", f"备份参数库失败：{e}")
            update_status_and_progress("操作失败", 0)
    else:
        messagebox.showinfo("提示", "保存已取消")
        update_status_and_progress("保存已取消", 0)

def generate_ini_from_library():
    selected_items = library_treeview.selection()
    if not selected_items:
        messagebox.showerror("错误", "请选择要生成INI的参数")
        return

    item_id = selected_items[0]
    selected_index = library_treeview.index(item_id)
    selected_entry = parameter_library[selected_index]
    
    save_config(source_data=selected_entry)

def update_library_listbox():
    # 清空现有列表
    for item in library_treeview.get_children():
        library_treeview.delete(item)
    
    # 重新插入参数
    for entry in parameter_library:
        if not isinstance(entry, dict):
            entry = {"id": "", "name": "", "info": {}}
        # 获取信息字段的值，如果不存在则使用空字符串
        info_values = [entry.get("info", {}).get(field[0], "") for field in info_fields]
        display_values = [entry.get("id", ""), entry.get("name", "")] + info_values
        library_treeview.insert("", "end", values=display_values)

# Create main window
root = tk.Tk()
root.title("天津一新管道设备有限公司")
root.geometry("1200x900")

# Set up theme
style = ttk.Style()
root.configure(bg="#F2F2F7")
style.theme_use("clam")

# --- 字体和 Treeview 样式修改以支持更大的字体和完整的表头显示 ---
# 统一将所有非 Treeview 字体增大到 19 号
font_size = 19
# Treeview 字体保持 18 号不变
treeview_font_size = 18
# Entry 字体设置为 30 号
entry_font_size = 30 

style.configure("TLabel", background="#F2F2F7", foreground="#1C2526", font=("Arial", font_size)) 
style.configure("TButton", background="#007AFF", foreground="white", font=("Arial", font_size), padding=6) 
style.map("TButton", background=[("active", "#005BB5")], foreground=[("active", "white")])
style.configure("TEntry", fieldbackground="#FFFFFF", foreground="#1C2526", font=("Consolas", entry_font_size), padding=4) 
style.configure("TNotebook", background="#F2F2F7")
style.configure("TFrame", background="#F2F2F7")

style.configure("TNotebook.Tab", background="#EFEFEF", foreground="#333333", font=("Arial", font_size), padding=[10, 5]) 
style.map("TNotebook.Tab",
    background=[("selected", "#007AFF")],
    foreground=[("selected", "white")]
)

# 新增 Treeview 样式：表头和内容字体保持 18 号不变
style.configure("Treeview.Heading", font=("Arial", treeview_font_size, "bold"), foreground="#1C2526") 
style.configure("Treeview", font=("Arial", treeview_font_size), rowheight=30) 
# --- 字体和 Treeview 样式修改结束 ---


# Chinese mapping table
key_map = {
    "totalCircle": "总圈数",
    "jointOdd_startJoint_angle": "奇数层起始点角度",
    "jointOdd_startJoint_baseLen": "奇数层尾尾相接长度",
    "jointOdd_startJoint_errCorrLen": "奇数层尾尾相接长度偏差",
    "jointOdd_stopJoint_angle": "奇数层收弧点角度",
    "jointOdd_stopJoint_baseLen": "奇数层首首接重合长度",
    "jointOdd_stopJoint_errCorrLen": "奇数层首首接重合长度偏差",
    "jointEven_startJoint_angle": "偶数层起始点角度",
    "jointEven_startJoint_baseLen": "偶数层尾尾相接长度",
    "jointEven_startJoint_errCorrLen": "偶数层首首相接长度偏差",
    "jointEven_stopJoint_angle": "偶数层收弧点角度",
    "jointEven_stopJoint_baseLen": "偶数层首首接重合长度",
    "jointEven_stopJoint_errCorrLen": "偶数层首首接重合长度偏差",
    "seekingSpeed": "焊接小车返回速度",
    "startJointReverseSpeed": "首首相接重合长度反向速度",
    "arcStartWaitTimeMs": "起弧等待时间",
    "arcEndCraterFillTimeMs": "收弧填弧坑时间",
    "autoMode_preWeld_gunDownDist": "自动模式下开始焊接前焊枪下移距离",
    "autoMode_postWeld_gunUpDist": "自动模式下完成焊接后焊枪上移距离",
}
# 段参数列表
seg_params = ["weldSpeed", "swingSpeed", "swingWidth", "swingLeftDelay", "swingRightDelay", "weldChannel", "weldVoltage", "weldFeedSpeed", "weldDynamicFeature"]
param_map = {
    "weldSpeed": "小车速度",
    "swingSpeed": "摆速",
    "swingWidth": "摆宽",
    "swingLeftDelay": "左摆时间",
    "swingRightDelay": "右摆时间",
    "weldChannel": "通道号",
    "weldVoltage": "微调电压",
    "weldFeedSpeed": "送丝速度",
    "weldDynamicFeature": "动态特性"
}
param_labels = [param_map[param] for param in seg_params]
defaults = [200, 8, 5.0, 80, 80, 2, 10.0, 3.5, 10]


# Global parameter library list
parameter_library = []

# Create Notebook
notebook = ttk.Notebook(root)

# --- Add "Parameter Info" Tab ---
info_frame = ttk.Frame(notebook)
notebook.add(info_frame, text="参数信息")

info_fields = [
    ("deviceType", "设备类型"),
    ("weldPosition", "焊接位置"),
    ("weldDirection", "焊接方向"),
    ("arcCharacteristic", "电弧特性"),
    ("swingMethod", "摆动方式"),
    ("grooveForm", "坡口形式"),
    ("grooveAngle", "坡口角度"),
    ("weldPathType", "焊道类型"),
    ("weldLayers", "焊接层数"),
    ("pipeMaterial", "管道材质"),
    ("pipeDiameter", "管道直径"),
    ("pipeWallThickness", "管壁厚度"),
    ("wireType", "焊丝类型"),
    ("wireDiameter", "焊丝直径"),
    ("wireModel", "焊丝型号")
]

# Create container for parameter info
info_canvas_container = ttk.Frame(info_frame)
info_canvas_container.pack(side="top", fill="both", expand=True)

canvas_info = tk.Canvas(info_canvas_container, bg="#F2F2F7", highlightthickness=0)
scrollbar_y_info = ttk.Scrollbar(info_canvas_container, orient="vertical", command=canvas_info.yview)
scrollbar_x_info = ttk.Scrollbar(info_frame, orient="horizontal", command=canvas_info.xview)
scrollable_frame_info = ttk.Frame(canvas_info)

canvas_info.configure(yscrollcommand=scrollbar_y_info.set, xscrollcommand=scrollbar_x_info.set)

scrollable_frame_info.bind(
    "<Configure>",
    lambda e: canvas_info.configure(scrollregion=canvas_info.bbox("all"))
)

canvas_info.create_window((0, 0), window=scrollable_frame_info, anchor="nw")

# Dynamically create three-column layout
num_cols = 3
num_fields = len(info_fields)

for i in range(num_fields):
    row = i // num_cols
    col = i % num_cols
    ttk.Label(scrollable_frame_info, text=info_fields[i][1]).grid(row=row, column=col*2, padx=5, pady=5, sticky="e")
    globals()[f"{info_fields[i][0]}_var"] = tk.StringVar()
    ttk.Entry(scrollable_frame_info, textvariable=globals()[f"{info_fields[i][0]}_var"]).grid(row=row, column=col*2+1, padx=5, pady=5, sticky="w")

canvas_info.pack(side="left", fill="both", expand=True)
scrollbar_y_info.pack(side="right", fill="y")
scrollbar_x_info.pack(side="bottom", fill="x")

# --- "Parameter Group" Tab ---
param_frame = ttk.Frame(notebook)
notebook.add(param_frame, text="参数组")

fields = [
    ("totalCircle", "总圈数", 10),
    ("jointOdd_startJoint_angle", "奇数层起始点角度", 1000),
    ("jointOdd_startJoint_baseLen", "奇数层尾尾相接长度", 20),
    ("jointOdd_startJoint_errCorrLen", "奇数层尾尾相接长度偏差", 0),
    ("jointOdd_stopJoint_angle", "奇数层收弧点角度", 19000),
    ("jointOdd_stopJoint_baseLen", "奇数层首首接重合长度", 10),
    ("jointOdd_stopJoint_errCorrLen", "奇数层首首相接重合长度偏差", 0),
    ("jointEven_startJoint_angle", "偶数层起始点角度", 35000),
    ("jointEven_startJoint_baseLen", "偶数层尾尾相接长度", 10),
    ("jointEven_startJoint_errCorrLen", "偶数层尾尾相接长度偏差", 0),
    ("jointEven_stopJoint_angle", "偶数层收弧点角度", 17000),
    ("jointEven_stopJoint_baseLen", "偶数层首首接重合长度", 10),
    ("jointEven_stopJoint_errCorrLen", "偶数层首首相接重合长度偏差", 0),
    ("seekingSpeed", "焊接小车返回速度", 800),
    ("startJointReverseSpeed", "首首相接重合长度反向速度", 200),
    ("arcStartWaitTimeMs", "起弧等待时间", 500),
    ("arcEndCraterFillTimeMs", "收弧填弧坑时间", 500),
    ("autoMode_preWeld_gunDownDist", "自动模式下开始焊接前焊枪下移距离", 2),
    ("autoMode_postWeld_gunUpDist", "自动模式下完成焊接后焊枪上移距离", 2)
]

param_canvas_container = ttk.Frame(param_frame)
param_canvas_container.pack(side="top", fill="both", expand=True)

canvas = tk.Canvas(param_canvas_container, bg="#F2F2F7", highlightthickness=0)
scrollbar = ttk.Scrollbar(param_canvas_container, orient="vertical", command=canvas.yview)
h_scrollbar = ttk.Scrollbar(param_frame, orient="horizontal", command=canvas.xview)
scrollable_frame = ttk.Frame(canvas)

canvas.configure(yscrollcommand=scrollbar.set, xscrollcommand=h_scrollbar.set)

scrollable_frame.bind(
    "<Configure>",
    lambda e: canvas.configure(scrollregion=canvas.bbox("all"))
)

canvas.create_window((0, 0), window=scrollable_frame, anchor="nw")

# 创建左侧输入框容器
input_frame = ttk.Frame(scrollable_frame, padding="20 20 20 20")
input_frame.pack(side="left", fill="y", anchor="center")

for i, (key, label, default) in enumerate(fields):
    ttk.Label(input_frame, text=label).grid(row=i, column=0, padx=15, pady=10, sticky="e")
    globals()[f"{key}_var"] = tk.StringVar(value=str(default))
    ttk.Entry(input_frame, textvariable=globals()[f"{key}_var"]).grid(row=i, column=1, padx=15, pady=10)

# 创建右侧图片容器 (简化处理，仅保留结构)
def resource_path(relative_path):
    """ Get absolute path to resource, works for dev and for PyInstaller """
    try:
        import sys
        base_path = sys._MEIPASS
    except Exception:
        base_path = os.path.abspath(".")

    return os.path.join(base_path, relative_path)

param_image_frame = ttk.Frame(scrollable_frame, padding="20 20 20 20")
param_image_frame.pack(side="right", fill="both", expand=True)

try:
    # 1. 确保获取的是打包后的内部路径
    image_path = get_resource_path("焊接点位图_v2.ppm")
    
    # 2. 诊断打印（打包时去掉 --windowed 就能在控制台看到）
    print(f"正在加载图片，路径为: {image_path}")
    if not os.path.exists(image_path):
        print(f"警告：图片文件不存在！")

    original_image = Image.open(image_path)
    resized_image = original_image.resize((750, 750), Image.LANCZOS)
    
    # 3. 【关键修改】使用全局变量防止 Linux 下图片被回收
    global param_image 
    param_image = ImageTk.PhotoImage(resized_image)
    
    image_label = ttk.Label(param_image_frame, image=param_image, background="#F2F2F7")
    
    # 4. 双重保险：在对象属性中也引用一次
    image_label.image = param_image 
    image_label.pack(fill="both", expand=True)
    
    print("图片成功加载并渲染。")

except FileNotFoundError:
    print("错误：未找到图片文件")
    error_label = ttk.Label(param_image_frame, text="图片文件【焊接点位图_v2.ppm】未找到", foreground="red", background="#F2F2F7")
    error_label.pack()
except Exception as e:
    print(f"加载图片失败详情: {e}")
    error_label = ttk.Label(param_image_frame, text="加载图片失败: " + str(e), foreground="red", background="#F2F2F7")
    error_label.pack()

canvas.pack(side="left", fill="both", expand=True)
scrollbar.pack(side="right", fill="y")
h_scrollbar.pack(side="bottom", fill="x")

# --- Circle tabs (10个圈) ---
for i in range(1, 11):
    circle_frame = ttk.Frame(notebook)
    notebook.add(circle_frame, text=f"第{i}圈")
    
    circle_canvas_container = ttk.Frame(circle_frame)
    circle_canvas_container.pack(side="top", fill="both", expand=True)

    canvas_circle = tk.Canvas(circle_canvas_container, bg="#F2F2F7", highlightthickness=0)
    scrollbar_circle = ttk.Scrollbar(circle_canvas_container, orient="vertical", command=canvas_circle.yview)
    h_scrollbar_circle = ttk.Scrollbar(circle_frame, orient="horizontal", command=canvas_circle.xview)
    scrollable_frame_circle = ttk.Frame(canvas_circle)
    
    canvas_circle.configure(yscrollcommand=scrollbar_circle.set, xscrollcommand=h_scrollbar_circle.set)

    scrollable_frame_circle.bind(
        "<Configure>",
        lambda e, cf=canvas_circle: cf.configure(scrollregion=cf.bbox("all"))
    )

    canvas_circle.create_window((0, 0), window=scrollable_frame_circle, anchor="nw")
    
    # 全局批量填写控制
    global_batch_frame = ttk.Frame(scrollable_frame_circle)
    ttk.Label(global_batch_frame, text=f"将【第{i}圈】参数批量填写到以下圈号 (1-10, 例如 1 或 1-5 或 1,3,5)").grid(row=0, column=0, padx=15, pady=10, sticky="e")
    globals()[f"circle{i}_circle_select_var"] = tk.StringVar()
    ttk.Entry(global_batch_frame, textvariable=globals()[f"circle{i}_circle_select_var"]).grid(row=0, column=1, padx=15, pady=10)
    ttk.Button(global_batch_frame, text="全局批量填写", command=lambda cn=i: apply_batch(cn)).grid(row=0, column=2, padx=15, pady=10)
    global_batch_frame.grid(row=0, column=0, columnspan=12, pady=10) # 调整 columnspan

    # 布局优化：将 padx 调整为 5，Entry width 调整为 5
    padding = 5
    entry_width = 5

    # 第一行：圈级参数 (横向排列)
    
    # 1. 摆动模式 (Col 0, 1)
    ttk.Label(scrollable_frame_circle, text="摆动模式").grid(row=1, column=0, padx=padding, pady=10, sticky="e")
    globals()[f"circle{i}_swingMode_var"] = tk.StringVar(value="1")
    ttk.Entry(scrollable_frame_circle, textvariable=globals()[f"circle{i}_swingMode_var"], width=entry_width).grid(row=1, column=1, padx=padding, pady=10)

    # 2. 焊枪移动方向 (Col 2, 3)
    ttk.Label(scrollable_frame_circle, text="焊枪移动方向").grid(row=1, column=2, padx=padding, pady=10, sticky="e")
    globals()[f"circle{i}_postWeld_moveDir_var"] = tk.StringVar(value="0") 
    ttk.Entry(scrollable_frame_circle, textvariable=globals()[f"circle{i}_postWeld_moveDir_var"], width=entry_width).grid(row=1, column=3, padx=padding, pady=10)
    
    # 3. 焊枪左右移距离 (Col 4, 5) 
    ttk.Label(scrollable_frame_circle, text="焊枪左右移距离").grid(row=1, column=4, padx=padding, pady=10, sticky="e")
    globals()[f"circle{i}_postWeld_moveDist_var"] = tk.StringVar(value="10") 
    ttk.Entry(scrollable_frame_circle, textvariable=globals()[f"circle{i}_postWeld_moveDist_var"], width=entry_width).grid(row=1, column=5, padx=padding, pady=10)
    
    # 4. 热起弧开关标志位 (Col 6, 7)
    ttk.Label(scrollable_frame_circle, text="热起弧开关").grid(row=1, column=6, padx=padding, pady=10, sticky="e")
    globals()[f"circle{i}_arcStart_enable_var"] = tk.StringVar(value="1") 
    ttk.Entry(scrollable_frame_circle, textvariable=globals()[f"circle{i}_arcStart_enable_var"], width=entry_width).grid(row=1, column=7, padx=padding, pady=10)
    
    # 5. 填弧坑开关标志位 (Col 8, 9) 
    ttk.Label(scrollable_frame_circle, text="填弧坑开关").grid(row=1, column=8, padx=padding, pady=10, sticky="e")
    globals()[f"circle{i}_arcEnd_enable_var"] = tk.StringVar(value="1") 
    ttk.Entry(scrollable_frame_circle, textvariable=globals()[f"circle{i}_arcEnd_enable_var"], width=entry_width).grid(row=1, column=9, padx=padding, pady=10)
    
    # 第二行：批量点号选择
    ttk.Label(scrollable_frame_circle, text="目标焊接点 (1-18, 例如 1 或 1-5 或 1,3,5)").grid(row=2, column=0, padx=15, pady=10, sticky="e")
    globals()[f"circle{i}_seg_select_var"] = tk.StringVar()
    ttk.Entry(scrollable_frame_circle, textvariable=globals()[f"circle{i}_seg_select_var"]).grid(row=2, column=1, padx=15, pady=10, columnspan=9)
    
    # 第三行：批量参数标题行
    ttk.Label(scrollable_frame_circle, text="批量参数").grid(row=3, column=0, padx=15, pady=10, sticky="e")
    for k, param in enumerate(seg_params):
        ttk.Label(scrollable_frame_circle, text=param_map[param]).grid(row=3, column=k+1, padx=10, pady=10)
    
    # 第四行：批量参数输入框
    for k in range(len(seg_params)):
        param = seg_params[k]
        globals()[f"circle{i}_batch_{param}_var"] = tk.StringVar(value=str(defaults[k]))
        ttk.Entry(scrollable_frame_circle, textvariable=globals()[f"circle{i}_batch_{param}_var"], width=5).grid(row=4, column=k+1, padx=10, pady=10)
    ttk.Button(scrollable_frame_circle, text="批量填写", command=lambda cn=i: apply_batch_per_circle(cn)).grid(row=4, column=10, padx=15, pady=10)

    # 焊接点 (1-18) 参数表格
    for j in range(1, 19):
        ttk.Label(scrollable_frame_circle, text=f"点{j}").grid(row=j+4, column=0, padx=15, pady=10, sticky="e")
        for k in range(len(seg_params)):
            param = seg_params[k]
            globals()[f"circle{i}_seg{j}_{param}_var"] = tk.StringVar(value=str(defaults[k]))
            ttk.Entry(scrollable_frame_circle, textvariable=globals()[f"circle{i}_seg{j}_{param}_var"], width=5).grid(row=j+4, column=k+1, padx=10, pady=10)

    last_seg_row = 4 + 18 
    gap = 2
    
    # segStart 和 segStop 参数表格
    for idx, seg_type in enumerate(["segStart", "segStop"]):
        row_start = last_seg_row + gap + idx * (len(seg_params) + 2)
        
        # 标签行
        ttk.Label(scrollable_frame_circle, text=f"{seg_type}参数").grid(row=row_start, column=0, padx=15, pady=10, sticky="e")
        for k, label in enumerate(param_labels):
            ttk.Label(scrollable_frame_circle, text=label).grid(row=row_start-1, column=k+1, padx=10, pady=10)
        
        # 输入框行
        for k in range(len(seg_params)):
            param = seg_params[k]
            globals()[f"circle{i}_{seg_type}_{param}_var"] = tk.StringVar(value=str(defaults[k]))
            ttk.Entry(scrollable_frame_circle, textvariable=globals()[f"circle{i}_{seg_type}_{param}_var"], width=5).grid(row=row_start, column=k+1, padx=10, pady=10)
    
    # 生成配置文件按钮
    ttk.Button(scrollable_frame_circle, text="生成配置文件", command=save_config).grid(row=row_start + 2, column=0, columnspan=11, pady=20)
    
    canvas_circle.pack(side="left", fill="both", expand=True)
    scrollbar_circle.pack(side="right", fill="y")
    h_scrollbar_circle.pack(side="bottom", fill="x")

# --- "Parameter Library" Tab ---
library_frame = ttk.Frame(notebook)
notebook.add(library_frame, text="参数库")

library_add_frame = ttk.Frame(library_frame)
library_add_frame.pack(padx=20, pady=10, fill="x")
ttk.Label(library_add_frame, text="新参数ID:").pack(side="left", padx=(0, 5))
library_id_var = tk.StringVar()
ttk.Entry(library_add_frame, textvariable=library_id_var, width=10).pack(side="left", padx=(0, 20))

ttk.Label(library_add_frame, text="新参数名称:").pack(side="left", padx=(0, 5))
library_name_var = tk.StringVar()
ttk.Entry(library_add_frame, textvariable=library_name_var, width=20).pack(side="left", padx=(0, 20))

ttk.Button(library_add_frame, text="保存/更新参数到库", command=save_or_update_library).pack(side="left", padx=(0, 5))

library_controls_frame = ttk.Frame(library_frame)
library_controls_frame.pack(padx=20, pady=20, fill="x")

ttk.Button(library_controls_frame, text="删除选中参数", command=delete_from_library).pack(side="left", padx=(0, 5))
ttk.Button(library_controls_frame, text="上移", command=move_up_in_library).pack(side="left", padx=(0, 5))
ttk.Button(library_controls_frame, text="下移", command=move_down_in_library).pack(side="left", padx=(0, 5))
ttk.Button(library_controls_frame, text="编辑选中参数", command=edit_from_library).pack(side="left", padx=(0, 5))
ttk.Button(library_controls_frame, text="将选中的参数生成INI", command=generate_ini_from_library).pack(side="left", padx=(0, 5))

library_io_frame = ttk.Frame(library_frame)
library_io_frame.pack(padx=20, pady=10, fill="x")
# 修改：将 '保存参数库' 按钮改为 JSON 导出备份功能
ttk.Button(library_io_frame, text="导出参数库备份 (JSON)", command=save_library).pack(side="left", padx=(0, 5))
# 修改：新增 JSON 导入按钮
ttk.Button(library_io_frame, text="导入参数库备份 (JSON)", command=load_library_from_json).pack(side="left", padx=(0, 5)) 
# 修改：将 '加载参数库' 按钮改为从数据库重新加载功能
ttk.Button(library_io_frame, text="重置并从数据库加载", command=load_library).pack(side="left", padx=(0, 5))

library_list_frame = ttk.Frame(library_frame)
library_list_frame.pack(padx=20, pady=10, fill="both", expand=True)

columns = ("id", "name") + tuple(field[0] for field in info_fields)
column_names = ("ID号", "名称") + tuple(field[1] for field in info_fields)
library_treeview = ttk.Treeview(library_list_frame, columns=columns, show="headings")

# 循环设置列标题和宽度
for i, (col, name) in enumerate(zip(columns, column_names)):
    library_treeview.heading(col, text=name, anchor="w")
    
    # 调整列宽 
    if col == "id":
        width_val = 100 
    elif col == "name":
        width_val = 150 
    else:
        # 为参数信息列设置更大的宽度 (150)，确保中文标题完整显示
        width_val = 150 
        
    # 关键修改：设置 width 和 minwidth，并移除 stretch
    library_treeview.column(col, width=width_val, minwidth=width_val, stretch=tk.NO)

library_treeview["displaycolumns"] = columns


library_treeview.pack(side="left", fill="both", expand=True)

library_scrollbar = ttk.Scrollbar(library_list_frame, orient="vertical", command=library_treeview.yview)
library_scrollbar.pack(side="right", fill="y")

# **将横向滚动条连接到 library_frame 的底部**
library_h_scrollbar = ttk.Scrollbar(library_frame, orient="horizontal", command=library_treeview.xview)
library_h_scrollbar.pack(side="bottom", fill="x")

library_treeview.config(yscrollcommand=library_scrollbar.set, xscrollcommand=library_h_scrollbar.set)

notebook.pack(expand=True, fill="both", padx=20, pady=20)

# 状态栏
status_frame = ttk.Frame(root)
status_frame.pack(side="bottom", fill="x", padx=20, pady=10)

status_label = ttk.Label(status_frame, text="準備就緒", anchor="w")
status_label.pack(side="left", fill="x", expand=True)

progress_bar = ttk.Progressbar(status_frame, orient="horizontal", mode="determinate")
progress_bar.pack(side="right", fill="x", padx=(10, 0), ipadx=50)

# -------------------------------------------------------------
# <<< 初始化和加载：在主窗口启动前，加载参数库 >>>
# 这里的 _load_parameter_library() 调用 _get_db_connection()，
# _get_db_connection() 会强制调用 _initialize_db()，确保初始化。
if _load_parameter_library():
    update_library_listbox()
else:
    # 数据库是空的，或者加载失败，显示警告并以空库启动
    db_name = os.path.basename(DATABASE_PATH)
    # 不再强制弹出警告，避免烦扰用户
    logging.warning(f"参数库 ({db_name}) 加载失败或为空，以空库启动。")

# -------------------------------------------------------------

try:
    root.mainloop()
except KeyboardInterrupt:
    logging.info("Program interrupted by user")
    print("程序被用户中断")
    root.destroy()