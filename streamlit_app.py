import streamlit as st
import pandas as pd
import numpy as np
import math
import json
import plotly.express as px
import copy

# ==========================================
# 1. PHYSICS ENGINE
# ==========================================


class Thermodynamics:
    PROPS = {
        "Water": {"Cp": 4.18, "Rho": 1000, "Hvap_std": 2260, "A": 5.0768, "B": 1659.1, "C": -45.87},
        "Ethanol": {"Cp": 2.44, "Rho": 789, "Hvap_std": 841, "A": 5.24677, "B": 1598.673, "C": -46.424},
        "Hexane": {"Cp": 2.26, "Rho": 655, "Hvap_std": 335, "A": 4.00266, "B": 1171.53, "C": -48.784},
        "Steel_316L": {"Cp": 0.50, "Rho": 8000, "Conductivity": 16.3},
        "Biomass": {"Cp": 1.50, "Rho": 400}
    }

    @staticmethod
    def get_sat_temp(component, pressure_bar_a):
        props = Thermodynamics.PROPS.get(component)
        if not props:
            return 100.0
        if pressure_bar_a <= 0.001:
            pressure_bar_a = 0.001
        try:
            val = props["A"] - math.log10(pressure_bar_a)
            t_kelvin = (props["B"] / val) - props["C"]
            return t_kelvin - 273.15
        except:
            return 100.0

    @staticmethod
    def get_steam_properties(pressure_bar_g):
        p_abs = pressure_bar_g + 1.013
        t_sat = 100 * (p_abs ** 0.24)
        h_vap = 2257 - (p_abs * 22) + (p_abs**0.5 * 5)
        h_sensible = 4.18 * t_sat
        h_total = h_sensible + h_vap
        return t_sat, h_vap, h_total

    @staticmethod
    def calc_wet_bulb(T_dry, RH):
        return T_dry * math.atan(0.151977 * (RH + 8.313659)**0.5) + math.atan(T_dry + RH) - math.atan(RH - 1.676331) + 0.00391838 * (RH**1.5) * math.atan(0.023101 * RH) - 4.686035


class EquipmentPhysics:
    @staticmethod
    def calculate_specs(row):
        volume_liters = float(row["Volume_L"])
        wall_mm = float(row["Wall_mm"])
        has_jacket = bool(row["Jacketed"])

        vol_m3 = volume_liters / 1000.0
        aspect_ratio = 1.5

        radius = (vol_m3 / (3 * math.pi * aspect_ratio/2))**(1/3)
        diameter = 2 * radius
        height = diameter * aspect_ratio

        area_inner = (math.pi * diameter * height) + (2 * math.pi * radius**2)
        vol_steel_inner = area_inner * (wall_mm / 1000)

        area_jacket = 0.0
        vol_steel_jacket = 0.0
        if has_jacket:
            area_jacket = ((math.pi * diameter * height) +
                           (math.pi * radius**2))
            vol_steel_jacket = area_jacket * (wall_mm / 1000)

        total_vol_steel = vol_steel_inner + vol_steel_jacket
        mass_steel = total_vol_steel * \
            Thermodynamics.PROPS["Steel_316L"]["Rho"]

        return mass_steel, area_jacket, diameter, height


# ==========================================
# 2. SESSION INIT
# ==========================================
st.set_page_config(layout="wide", page_title="Process Engineering Twin")

if "equipment_db" not in st.session_state:
    default_data = [
        {"ID": "TK-101", "Type": "Agitated Tank", "Volume_L": 1000.0,
            "Wall_mm": 4.0, "Jacketed": True, "U_Value": 600.0, "Motor_kW": 3.0},
        {"ID": "FFE-201", "Type": "Falling Film", "Volume_L": 200.0,
            "Wall_mm": 3.0, "Jacketed": True, "U_Value": 1200.0, "Motor_kW": 5.0},
        {"ID": "VAC-301", "Type": "Vacuum Evap", "Volume_L": 500.0,
            "Wall_mm": 5.0, "Jacketed": True, "U_Value": 1000.0, "Motor_kW": 2.0},
        {"ID": "COND-401", "Type": "Condenser", "Volume_L": 50.0,
            "Wall_mm": 2.0, "Jacketed": True, "U_Value": 1500.0, "Motor_kW": 0.0},
    ]
    st.session_state.equipment_db = pd.DataFrame(default_data)

if "process_map" not in st.session_state:
    st.session_state.process_map = {"Process A": []}

if "factory_qty" not in st.session_state:
    st.session_state.factory_qty = {"Process A": 1}

# ==========================================
# 3. UTILITY CALLBACKS
# ==========================================


def load_config_callback():
    uploaded_file = st.session_state.uploaded_file_key
    if uploaded_file is not None:
        try:
            data = json.load(uploaded_file)
            new_eq = pd.DataFrame(data["equipment"])
            st.session_state.equipment_db = new_eq
            st.session_state.staging_eq_df = new_eq.copy()
            st.session_state.process_map = data["processes"]
            st.session_state.factory_qty = data["quantities"]
            utils = data.get("utilities", {})
            for k, v in utils.items():
                st.session_state[k] = v
            st.toast("✅ Configuration Loaded Successfully!")
        except Exception as e:
            st.error(f"Import Failed: {e}")


# ==========================================
# 4. SIDEBAR UTILITIES
# ==========================================
with st.sidebar:
    st.header("🏭 Global Settings")
    with st.expander("Utility Parameters", expanded=True):
        u_steam_p = st.number_input(
            "Steam P (bar g)", value=3.0, step=0.1, key="u_steam_p")
        t_sat, h_fg, h_steam_total = Thermodynamics.get_steam_properties(
            u_steam_p)
        st.info(f"💨 **T_sat:** {t_sat:.1f}°C | **Latent:** {h_fg:.0f} kJ/kg")
        u_cw_in = st.number_input(
            "CW In (°C)", value=30.0, step=0.5, key="u_cw_in")
        u_cw_out = st.number_input(
            "CW Out Target (°C)", value=35.0, step=0.5, key="u_cw_out")
        u_gly_in = st.number_input(
            "Glycol In (°C)", value=-20.0, step=0.5, key="u_gly_in")
        u_amb = st.number_input(
            "Ambient (°C)", value=25.0, step=0.5, key="u_amb")
        u_rh = st.number_input(
            "Ambient RH (%)", value=60.0, step=1.0, key="u_rh")

    st.divider()

    def export_scenario():
        scenario = {
            "equipment": st.session_state.equipment_db.to_dict(orient="records"),
            "processes": st.session_state.process_map,
            "quantities": st.session_state.factory_qty,
            "utilities": {
                "u_steam_p": st.session_state.u_steam_p,
                "u_cw_in": st.session_state.u_cw_in,
                "u_cw_out": st.session_state.u_cw_out,
                "u_gly_in": st.session_state.u_gly_in,
                "u_amb": st.session_state.u_amb,
                "u_rh": st.session_state.u_rh
            }
        }
        return json.dumps(scenario, indent=4)

    st.download_button("💾 Export Scenario",
                       export_scenario(), "full_scenario.json")
    st.file_uploader("📂 Import Scenario", type=[
                     "json"], key="uploaded_file_key", on_change=load_config_callback)

# ==========================================
# 5. TAB 1: EQUIPMENT
# ==========================================
tab_eq, tab_proc, tab_calc, tab_sum, tab_ref = st.tabs([
    "🛠️ Equipment Fleet",
    "⚗️ Process Definition",
    "📝 Detailed Calculation",
    "📊 Factory Dashboard",
    "📚 Engineering Reference"
])

with tab_eq:
    st.markdown("### Equipment Specification")
    if "staging_eq_df" not in st.session_state:
        st.session_state.staging_eq_df = st.session_state.equipment_db.copy()

    edited_df = st.data_editor(
        st.session_state.staging_eq_df,
        num_rows="dynamic",
        use_container_width=True,
        key="eq_editor",
        column_config={
            "Jacketed": st.column_config.CheckboxColumn("Jacketed?", default=True),
            "U_Value": st.column_config.NumberColumn("U-Value", min_value=1, max_value=5000),
            "Motor_kW": st.column_config.NumberColumn("Motor (kW)", min_value=0.0)
        }
    )

    if st.button("💾 Save Changes", type="primary"):
        st.session_state.equipment_db = edited_df.copy()
        st.session_state.staging_eq_df = edited_df.copy()
        st.success("Database Updated!")

    st.divider()
    st.markdown("#### 📐 Geometric Physics Preview (Saved Data)")
    preview_rows = []
    for idx, row in st.session_state.equipment_db.iterrows():
        try:
            m_st, area, d, h = EquipmentPhysics.calculate_specs(row)
            preview_rows.append({
                "ID": row["ID"],
                "Mass Steel (kg)": int(m_st),
                "Jacket Area (m²)": round(area, 2) if row["Jacketed"] else 0.0,
                "Dimensions": f"{d:.2f}m Ø x {h:.2f}m H"
            })
        except:
            pass

    st.dataframe(pd.DataFrame(preview_rows), use_container_width=True)

# ==========================================
# 6. TAB 2: MULTI-PROCESS DEFINITION
# ==========================================
with tab_proc:
    st.markdown("### 1. Process Management")
    c_mgmt1, c_mgmt2 = st.columns([1, 1])

    with c_mgmt1:
        proc_names = list(st.session_state.process_map.keys())
        current_proc_name = st.selectbox(
            "Select Process", proc_names, key="proc_sel_edit") if proc_names else None

    with c_mgmt2:
        new_name = st.text_input("New Process Name")
        b1, b2, b3 = st.columns(3)
        if b1.button("Create"):
            if new_name:
                st.session_state.process_map[new_name] = []
                st.session_state.factory_qty[new_name] = 1
                st.rerun()
        if b2.button("Duplicate") and current_proc_name and new_name:
            st.session_state.process_map[new_name] = copy.deepcopy(
                st.session_state.process_map[current_proc_name])
            st.session_state.factory_qty[new_name] = st.session_state.factory_qty[current_proc_name]
            st.success(f"Duplicated {current_proc_name} to {new_name}")
            st.rerun()
        if b3.button("Delete") and current_proc_name:
            del st.session_state.process_map[current_proc_name]
            del st.session_state.factory_qty[current_proc_name]
            st.rerun()

    st.divider()

    if current_proc_name:
        c_qty1, c_qty2 = st.columns([1, 3])
        current_qty_val = st.session_state.factory_qty.get(
            current_proc_name, 1)
        new_qty_val = c_qty1.number_input(
            "Parallel Lines", 0, 100, current_qty_val, key=f"qty_{current_proc_name}")
        st.session_state.factory_qty[current_proc_name] = new_qty_val

        st.markdown("##### Steps Sequence")
        if st.button("➕ Add Step"):
            step = {"op": "Heating", "eq": None, "fluid": "Ethanol", "mass": 1000.0, "p1": 20.0,
                    "p2": 60.0, "time": 1.0, "vac": 1.013, "cool_type": "Glycol", "motor_on": True}
            st.session_state.process_map[current_proc_name].append(step)
            st.rerun()

        current_steps = st.session_state.process_map[current_proc_name]
        eq_ids = st.session_state.equipment_db["ID"].tolist()
        fluids = ["Ethanol", "Hexane", "Water"]

        if not current_steps:
            st.info("No steps defined.")

        indices_to_swap = None
        indices_to_delete = None
        for i, step in enumerate(current_steps):
            sk = f"{current_proc_name}_{i}"
            with st.container():
                c_ctrl, c_op, c_eq, c_fl, c_mot = st.columns([0.5, 2, 2, 2, 1])

                with c_ctrl:
                    if i > 0 and st.button("⬆️", key=f"u_{sk}"):
                        indices_to_swap = (i, i-1)
                    if i < len(current_steps)-1 and st.button("⬇️", key=f"d_{sk}"):
                        indices_to_swap = (i, i+1)

                op_opts = ["Heating", "Direct Steam Injection",
                           "Evaporation", "Cooling", "Condensation"]
                curr_op_idx = op_opts.index(
                    step['op']) if step['op'] in op_opts else 0
                step['op'] = c_op.selectbox(
                    f"Step {i+1} Op", op_opts, index=curr_op_idx, key=f"{sk}_op", label_visibility="collapsed")

                curr_eq_idx = eq_ids.index(
                    step['eq']) if step.get('eq') in eq_ids else 0
                step['eq'] = c_eq.selectbox(
                    f"Step {i+1} Eq", eq_ids, index=curr_eq_idx, key=f"{sk}_eq", label_visibility="collapsed")

                curr_fl_idx = fluids.index(step['fluid']) if step.get(
                    'fluid') in fluids else 0
                step['fluid'] = c_fl.selectbox(
                    f"Step {i+1} Fl", fluids, index=curr_fl_idx, key=f"{sk}_fl", label_visibility="collapsed")

                step['motor_on'] = c_mot.checkbox(
                    "⚡ Agitator", value=step.get('motor_on', False), key=f"{sk}_mo")

                c1, c2, c3, c4, c5 = st.columns([2, 2, 2, 2, 1])

                if step['op'] == "Heating":
                    step['mass'] = c1.number_input(
                        "Mass (kg)", value=float(step['mass']), key=f"{sk}_m")
                    step['p1'] = c2.number_input(
                        "Start T", value=float(step['p1']), key=f"{sk}_p1")
                    step['p2'] = c3.number_input(
                        "Target T", value=float(step['p2']), key=f"{sk}_p2")
                    step['time'] = c4.number_input("Time (h)", value=float(
                        step['time']), min_value=0.1, key=f"{sk}_t")
                elif step['op'] == "Direct Steam Injection":
                    step['mass'] = c1.number_input(
                        "Steam Flow (kg/h)", value=float(step['mass']), key=f"{sk}_m")
                    step['time'] = c4.number_input("Time (h)", value=float(
                        step['time']), min_value=0.1, key=f"{sk}_t")
                    c2.caption("Injects Steam directly")
                    c3.empty()
                elif step['op'] == "Evaporation":
                    step['mass'] = c1.number_input(
                        "Mass (kg)", value=float(step['mass']), key=f"{sk}_m")
                    step['vac'] = c2.number_input("Bar(a)", value=float(
                        step.get('vac', 1.0)), step=0.01, key=f"{sk}_v")
                    bp = Thermodynamics.get_sat_temp(
                        step['fluid'], step['vac'])
                    c3.metric("BP", f"{bp:.1f}°C")
                    step['p1'] = bp
                    step['time'] = c4.number_input("Time (h)", value=float(
                        step['time']), min_value=0.1, key=f"{sk}_t")
                elif step['op'] == "Cooling":
                    step['mass'] = c1.number_input(
                        "Mass (kg)", value=float(step['mass']), key=f"{sk}_m")
                    step['p1'] = c2.number_input(
                        "Start T", value=float(step['p1']), key=f"{sk}_p1")
                    step['p2'] = c3.number_input(
                        "End T", value=float(step['p2']), key=f"{sk}_p2")
                    step['time'] = c4.number_input("Time (h)", value=float(
                        step['time']), min_value=0.1, key=f"{sk}_t")
                    # FIX: Sticky radio button index
                    cool_opts = ["Glycol", "Cooling Water"]
                    try:
                        c_idx = cool_opts.index(
                            step.get('cool_type', 'Glycol'))
                    except:
                        c_idx = 0
                    step['cool_type'] = st.radio(
                        "Medium", cool_opts, index=c_idx, horizontal=True, key=f"{sk}_ct")
                elif step['op'] == "Condensation":
                    step['mass'] = c1.number_input(
                        "Vap Mass", value=float(step['mass']), key=f"{sk}_m")
                    step['p1'] = c2.number_input(
                        "Vap T", value=float(step['p1']), key=f"{sk}_p1")
                    step['p2'] = c3.number_input(
                        "Liq T", value=float(step['p2']), key=f"{sk}_p2")
                    step['time'] = c4.number_input("Time (h)", value=float(
                        step['time']), min_value=0.1, key=f"{sk}_t")

                if c5.button("🗑️", key=f"del_{sk}"):
                    indices_to_delete = i
                st.divider()

        if indices_to_swap:
            i1, i2 = indices_to_swap
            current_steps[i1], current_steps[i2] = current_steps[i2], current_steps[i1]
            st.session_state.process_map[current_proc_name] = current_steps
            st.rerun()
        if indices_to_delete is not None:
            del current_steps[indices_to_delete]
            st.session_state.process_map[current_proc_name] = current_steps
            st.rerun()

# ==========================================
# 7. CALCULATOR ENGINE
# ==========================================


def calculate_single_process(steps_list):
    res = {"steam_kg": 0, "cw_kwh": 0, "gly_kwh": 0, "elec_kwh": 0, "logs": []}
    t_steam_sat, h_fg, h_steam_total = Thermodynamics.get_steam_properties(
        st.session_state.u_steam_p)

    for i, step in enumerate(steps_list):
        log_entry = {"Step": f"{i+1}. {step['op']}", "Formula": "", "Sub": "",
                     "Result": "", "Utility": "", "Check": "", "Constants": ""}
        try:
            eq_row = st.session_state.equipment_db[st.session_state.equipment_db['ID']
                                                   == step['eq']].iloc[0]
            m_st, area_avail, _, _ = EquipmentPhysics.calculate_specs(eq_row)
            u_val = eq_row["U_Value"]
            motor = eq_row["Motor_kW"]
        except:
            m_st = 0
            area_avail = 0
            u_val = 1
            motor = 0

        props = Thermodynamics.PROPS[step['fluid']]
        time_h = step['time']

        # --- OP LOGIC ---
        if step['op'] == "Heating":
            dt = step['p2'] - step['p1']
            q_fluid = step['mass'] * props['Cp'] * dt
            q_steel = m_st * 0.5 * dt
            q_total = q_fluid + q_steel
            power_kw = q_total / (time_h * 3600)
            stm = (power_kw * 3600) / h_fg

            log_entry["Constants"] = f"Cp_{{fluid}}={props['Cp']}, M_{{st}}={int(m_st)}"
            log_entry["Formula"] = (
                r"Q_{total} = (m_f C_{pf} + m_{st} C_{st}) \Delta T = "
                rf"({step['mass']} \cdot {props['Cp']} + {int(m_st)} \cdot 0.5) \cdot {dt:.1f} = \mathbf{{{q_total:.0f} \mathrm{{ kJ}}}}"
                r" \\ "
                r"P_{load} = Q / t = "
                rf"{q_total:.0f} / ({time_h:.2f} \cdot 3600) = \mathbf{{{power_kw:.1f} \mathrm{{ kW}}}}"
                r" \\ "
                r"\dot{m}_{steam} = P / H_{fg} = "
                rf"({power_kw:.1f} \cdot 3600) / {h_fg:.0f} = \mathbf{{{stm:.1f} \mathrm{{ kg/h}}}}"
            )

            res["steam_kg"] += stm * time_h
            if step['p2'] > t_steam_sat:
                log_entry["Check"] = f"⚠️ Target > Steam Temp"
            if area_avail > 0:
                lmtd = ((t_steam_sat - step['p1']) - (t_steam_sat - step['p2'])) / math.log(
                    (t_steam_sat - step['p1'])/(t_steam_sat - step['p2']) + 1e-5)
                req_area = (power_kw * 1000) / (u_val * lmtd)
                if req_area > area_avail:
                    log_entry["Check"] += f" ⚠️ Area Req {req_area:.1f} > Avail {area_avail:.1f}"

        elif step['op'] == "Direct Steam Injection":
            rate = step['mass']
            total_mass = rate * time_h
            energy_added = total_mass * h_steam_total

            log_entry["Constants"] = f"H_{{total}}={h_steam_total:.0f} kJ/kg"
            log_entry["Formula"] = (
                r"\dot{m}_{steam} = \mathbf{" + f"{rate}" + r" \mathrm{ kg/h}}"
                r" \\ "
                r"E_{added} = m_{tot} \cdot H_{total} = "
                rf"{total_mass:.1f} \cdot {h_steam_total:.0f} = \mathbf{{{energy_added:.0f} \mathrm{{ kJ}}}}"
            )
            res["steam_kg"] += total_mass

        elif step['op'] == "Evaporation":
            q_kj = step['mass'] * props['Hvap_std']
            power_kw = q_kj / (time_h * 3600)
            stm = (power_kw * 3600) / h_fg

            log_entry["Constants"] = f"Hvap={props['Hvap_std']}"
            log_entry["Formula"] = (
                r"Q = m \cdot H_{vap} = "
                rf"{step['mass']} \cdot {props['Hvap_std']} = \mathbf{{{q_kj:.0f} \mathrm{{ kJ}}}}"
                r" \\ "
                r"\dot{m}_{steam} = P / H_{fg} = "
                rf"({power_kw:.1f} \cdot 3600) / {h_fg:.0f} = \mathbf{{{stm:.1f} \mathrm{{ kg/h}}}}"
            )
            res["steam_kg"] += stm * time_h

        elif step['op'] == "Cooling":
            dt = abs(step['p2'] - step['p1'])
            q_tot = (step['mass']*props['Cp']*dt) + (m_st*0.5*dt)
            power_kw = q_tot / (time_h * 3600)
            cool_type = step.get('cool_type', 'Glycol')

            cp_u = 3.8 if cool_type == 'Glycol' else 4.18
            flow = (power_kw / (cp_u * 5)) * 3.6

            if cool_type == 'Glycol':
                res["gly_kwh"] += power_kw * time_h
            else:
                res["cw_kwh"] += power_kw * time_h

            log_entry["Constants"] = f"Cp_{{f}}={props['Cp']}, M_{{st}}={int(m_st)}"
            log_entry["Formula"] = (
                r"Q_{cool} = \sum m C_p \Delta T = \mathbf{" +
                f"{q_tot:.0f} \mathrm{{ kJ}}" + r"}"
                r" \\ "
                r"P_{load} = \mathbf{" + f"{power_kw:.1f} \mathrm{{ kW}}" + r"}"
                r" \\ "
                rf"\text{{Flow ({cool_type})}} = P / (C_p \cdot 5) = \mathbf{{{flow:.1f} \mathrm{{ m}}^3\mathrm{{/h}}}}"
            )

        elif step['op'] == "Condensation":
            q_kj = step['mass'] * (props['Hvap_std'] +
                                   props['Cp']*(step['p1']-step['p2']))
            power_kw = q_kj / (time_h * 3600)
            flow = (power_kw / (4.18 * 5)) * 3.6

            log_entry["Constants"] = f"Hvap={props['Hvap_std']}"
            log_entry["Formula"] = (
                r"Q = m(H_{vap} + C_p \Delta T) = \mathbf{" +
                f"{q_kj:.0f} \mathrm{{ kJ}}" + r"}"
                r" \\ "
                r"\dot{V}_{CW} = P / (4.18 \cdot 5) = \mathbf{" +
                f"{flow:.1f} \mathrm{{ m}}^3\mathrm{{/h}}" + r"}"
            )
            res["cw_kwh"] += power_kw * time_h

        if step.get('motor_on', False):
            e_kwh = motor * time_h
            res["elec_kwh"] += e_kwh
            if math.isnan(e_kwh):
                res["elec_kwh"] = 0

        res["logs"].append(log_entry)

    return res


# ==========================================
# 8. DETAILED LOG TAB
# ==========================================
with tab_calc:
    st.header("📝 Single Process Audit")
    proc_keys = list(st.session_state.process_map.keys())
    if proc_keys:
        inspect_proc = st.selectbox(
            "Select Process to Inspect", proc_keys, key="audit_proc_sel")
        steps = st.session_state.process_map[inspect_proc]
        calc_res = calculate_single_process(steps)

        st.markdown(f"**Analysis: {inspect_proc}**")
        for log in calc_res["logs"]:
            st.markdown(f"**{log['Step']}**")
            st.caption(f"**Parameters used:** {log['Constants']}")
            st.latex(log['Formula'])
            if log["Check"]:
                st.error(log["Check"])
            st.divider()
    else:
        st.info("Create a process first.")

# ==========================================
# 9. FACTORY DASHBOARD TAB
# ==========================================
with tab_sum:
    st.header("📊 Factory Dashboard")

    st.subheader("1. Breakdown per Process")

    table_rows = []
    grand_steam = 0
    grand_cw = 0
    grand_gly = 0
    grand_elec = 0

    # 1. Get unique processes
    unique_procs = list(st.session_state.factory_qty.keys())

    # 2. Generate CONSISTENT color map
    # We use Plotly's default sequence, looping if we have more processes than colors
    colors = px.colors.qualitative.Plotly
    proc_color_map = {proc: colors[i % len(colors)]
                      for i, proc in enumerate(unique_procs)}

    for proc_name, qty in st.session_state.factory_qty.items():
        steps = st.session_state.process_map.get(proc_name, [])
        if not steps:
            continue

        res = calculate_single_process(steps)

        u_stm = res["steam_kg"]
        u_cw = res["cw_kwh"]
        u_gly = res["gly_kwh"]
        u_elec = res["elec_kwh"]

        t_stm = u_stm * qty
        t_cw = u_cw * qty
        t_gly = u_gly * qty
        t_elec = u_elec * qty

        grand_steam += t_stm
        grand_cw += t_cw
        grand_gly += t_gly
        grand_elec += t_elec

        table_rows.append({
            "Process": proc_name,
            "Qty": qty,
            "Unit Steam (kg)": f"{u_stm:.0f}",
            "Total Steam (kg)": f"{t_stm:.0f}",
            "Unit Cooling (kWh)": f"{u_cw:.0f}",
            "Total Cooling (kWh)": f"{t_cw:.0f}",
            "Unit Glycol (kWh)": f"{u_gly:.0f}",
            "Total Glycol (kWh)": f"{t_gly:.0f}",
            "Unit Elec (kWh)": f"{u_elec:.0f}",
            "Total Elec (kWh)": f"{t_elec:.0f}"
        })

    st.dataframe(pd.DataFrame(table_rows), use_container_width=True)

    st.subheader("2. Factory Grand Totals")
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Total Steam", f"{grand_steam:.0f} kg")
    c2.metric("Total Cooling", f"{grand_cw:.0f} kWh")
    c3.metric("Total Glycol", f"{grand_gly:.0f} kWh")
    c4.metric("Total Elec", f"{grand_elec:.0f} kWh")

    st.divider()
    st.markdown("#### Energy Distribution")

    if table_rows:
        # Reconstruct clean numeric DF for plotting
        plot_data = []
        for r in table_rows:
            plot_data.append({
                "Process": r["Process"],
                "Steam": float(r["Total Steam (kg)"]),
                "Cooling": float(r["Total Cooling (kWh)"]),
                "Glycol": float(r["Total Glycol (kWh)"]),
                "Electricity": float(r["Total Elec (kWh)"])
            })
        df_p = pd.DataFrame(plot_data)

        # APPLY COLOR MAP TO ALL CHARTS
        c_p1, c_p2 = st.columns(2)
        with c_p1:
            st.plotly_chart(px.pie(df_p, names="Process", values="Steam", title="Steam Demand",
                            color="Process", color_discrete_map=proc_color_map), use_container_width=True)
        with c_p2:
            st.plotly_chart(px.pie(df_p, names="Process", values="Electricity", title="Electricity Demand",
                            color="Process", color_discrete_map=proc_color_map), use_container_width=True)

        c_p3, c_p4 = st.columns(2)
        with c_p3:
            st.plotly_chart(px.pie(df_p, names="Process", values="Cooling", title="Cooling Water Demand",
                            color="Process", color_discrete_map=proc_color_map), use_container_width=True)
        with c_p4:
            st.plotly_chart(px.pie(df_p, names="Process", values="Glycol", title="Glycol Demand",
                            color="Process", color_discrete_map=proc_color_map), use_container_width=True)

# ==========================================
# 10. REFERENCE TAB
# ==========================================
with tab_ref:
    st.header("📚 Engineering Reference")

    st.subheader("1. Interactive Steam & Vacuum Calculator")
    c_ref1, c_ref2 = st.columns(2)
    with c_ref1:
        st.markdown("**Steam Saturation Properties**")
        ref_p = st.slider("Pressure (bar g)", 0.0, 10.0, 3.0)
        ts, hfg, ht = Thermodynamics.get_steam_properties(ref_p)
        st.latex(
            rf"T_{{sat}} = {ts:.2f}^\circ \mathrm{{C}} \quad H_{{fg}} = {hfg:.0f} \mathrm{{kJ/kg}}")
    with c_ref2:
        st.markdown("**Boiling Point Calculator**")
        ref_fluid = st.selectbox(
            "Fluid", ["Ethanol", "Water", "Hexane"], key="ref_fl")
        ref_vac = st.number_input("Pressure (bar a)", 0.0, 10.0, 1.0, step=0.1)
        tb = Thermodynamics.get_sat_temp(ref_fluid, ref_vac)
        st.latex(
            rf"T_{{boil}} = {tb:.2f}^\circ \mathrm{{C}} \quad \text{{at }} {ref_vac} \text{{ bar}}")

    st.subheader("2. Key Formulas Used")
    st.markdown(r"""
    **A. Sensible Heat (Heating/Cooling)**
    $$ Q = m \cdot C_p \cdot \Delta T + m_{st} \cdot C_{p,st} \cdot \Delta T $$
    
    **B. Latent Heat (Evaporation/Condensation)**
    $$ Q = m \cdot H_{vap} $$
    
    **C. Direct Steam Injection**
    Calculates the total enthalpy added to the system by the steam mass flow.
    $$ E_{added} = \dot{m}_{steam} \cdot t \cdot H_{total} $$
    
    **D. Utility Flow Rates**
    $$ \dot{V} = \frac{P_{load}}{C_p \cdot \Delta T_{utility}} \cdot 3.6 $$
    *Standard $\Delta T$: Cooling Water = 5°C, Glycol = 5°C*
    """)

    st.subheader("3. Material Constants")
    st.dataframe(pd.DataFrame(Thermodynamics.PROPS).T)
