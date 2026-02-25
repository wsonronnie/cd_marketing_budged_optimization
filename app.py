
import streamlit as st
import pandas as pd
import plotly.express as px
import os

# --- SAYFA AYARLARI ---
st.set_page_config(page_title="2026 Bütçe Planlama v2", layout="wide")
st.title("📊 2026 Akıllı Bütçe Optimizasyon Dashboard'u")
st.markdown("Geçmiş (2025) ve Gelecek (2026) kıyaslamalı, filtrenebilir bütçe simülasyonu.")

# --- VERİ YÜKLEME ---
@st.cache_data
def load_data():
    current_folder = os.path.dirname(os.path.abspath(__file__))
    file_path = os.path.join(current_folder, 'data.csv')
    try:
        df = pd.read_csv(file_path)
        return df
    except:
        return pd.DataFrame()

df = load_data()
if df.empty:
    st.error("Veri yüklenemedi! data.csv dosyasını kontrol edin.")
    st.stop()

# --- BACKEND ENGINE (HESAPLAMA MOTORU - SABİT) ---
# Bu kısım veriyi hazırlar, filtrelemeden bağımsız çalışır.
AD_COEFFICIENT = 24.12

# Ağırlıklar
monthly_sales = df.groupby('month')['sales'].sum()
monthly_weights = (monthly_sales / monthly_sales.sum()).rename('month_weight')
state_sales = df.groupby('state')['sales'].sum()
state_weights = (state_sales / state_sales.sum()).rename('state_weight')

# Tier Belirleme
state_perf = df.groupby('state')[['cost', 'sales']].sum()
state_perf['ROAS'] = state_perf['sales'] / state_perf['cost']
q33 = state_perf['ROAS'].quantile(0.33)
q66 = state_perf['ROAS'].quantile(0.66)

def determine_tier(roas):
    if roas >= q66: return 'Tier 1 (Yildiz)'
    elif roas >= q33: return 'Tier 2 (Standart)'
    else: return 'Tier 3 (Dusuk)'

state_perf['Segment'] = state_perf['ROAS'].apply(determine_tier)
tier_map = state_perf['Segment'].to_dict()

def get_tier_multiplier(segment):
    if 'Tier 1' in segment: return 1.25
    elif 'Tier 3' in segment: return 0.50
    else: return 1.0

# Ana Veri Çerçevesini Oluşturma
df_2025 = df[df['year'] == 2025]
states_list = sorted(df['state'].unique())
months_list = sorted(df['month'].unique())

allocation_df = pd.DataFrame([(s, m) for s in states_list for m in months_list], columns=['state', 'month'])
allocation_df = allocation_df.merge(monthly_weights, on='month', how='left')
allocation_df = allocation_df.merge(state_weights, on='state', how='left')
allocation_df['Segment'] = allocation_df['state'].map(tier_map)
allocation_df['Multiplier'] = allocation_df['Segment'].apply(get_tier_multiplier)

# Skorlama
allocation_df['Score'] = allocation_df['month_weight'] * allocation_df['state_weight'] * allocation_df['Multiplier']
total_score = allocation_df['Score'].sum()

# Geçmiş Verileri Ekleme
base_data = df_2025.groupby(['state', 'month'])[['cost', 'sales']].sum().reset_index()
base_data.rename(columns={'cost': 'Old_Cost', 'sales': 'Old_Sales'}, inplace=True)
allocation_df = allocation_df.merge(base_data, on=['state', 'month'], how='left').fillna(0)

# --- SIDEBAR: FİLTRELER VE BÜTÇE ---
st.sidebar.header("⚙️ Simülasyon Ayarları")

# 1. Ana Bütçe Slider
target_budget = st.sidebar.slider("⭐ Toplam Yıllık Hedef Bütçe ($)", 500_000, 3_000_000, 1_100_000, 100_000)
st.sidebar.markdown("---")

# 2. Filtreler
st.sidebar.subheader("🔍 Detay Filtreleri")
selected_states = st.sidebar.multiselect("Eyalet Seçin", states_list, default=states_list[:5]) # İlk 5 varsayılan
selected_months = st.sidebar.multiselect("Ay Seçin", months_list, default=months_list)

# --- HESAPLAMA VE FİLTRELEME ---

# 1. Bütçeyi Dağıt (Filtreden önce tümüne dağıtılır)
allocation_df['Proposed_Budget'] = (allocation_df['Score'] / total_score) * target_budget

# 2. Tahminleri Hesapla
budget_diff = allocation_df['Proposed_Budget'] - allocation_df['Old_Cost']
allocation_df['Predicted_Sales'] = allocation_df['Old_Sales'] + (budget_diff * AD_COEFFICIENT)
allocation_df['Predicted_Sales'] = allocation_df['Predicted_Sales'].apply(lambda x: max(x, 0))

# 3. KPI'lar için Genel Toplamlar (Filtresiz)
total_sales_global = allocation_df['Predicted_Sales'].sum()
roi_global = total_sales_global / target_budget

# 4. Veriyi Filtrele (Görseller ve Tablo için)
filtered_df = allocation_df.copy()
if selected_states:
    filtered_df = filtered_df[filtered_df['state'].isin(selected_states)]
if selected_months:
    filtered_df = filtered_df[filtered_df['month'].isin(selected_months)]

# --- GÖSTERGE PANELİ (DASHBOARD) ---

# KPI Kartları (Genel Hedefler)
st.subheader("Ana Hedefler (Genel)")
c1, c2, c3 = st.columns(3)
c1.metric("🎯 Yıllık Hedef Bütçe", f"${target_budget:,.0f}")
c2.metric("📈 Tahmini Toplam Ciro", f"${total_sales_global:,.0f}")
c3.metric("🚀 Tahmini ROAS (Verim)", f"{roi_global:.2f}x")

st.divider()

# Grafikler Alanı
st.subheader("📊 Kıyaslama ve Dağılım Analizi (Filtreli Görünüm)")

col1, col2 = st.columns([3, 2]) # Sol tarafı biraz daha geniş tuttuk

with col1:
    # GRAFİK 1: EYALET BAZLI KIYASLAMA (BAR CHART)
    st.markdown("**Eyalet Bazında: 2025 Harcanan vs 2026 Önerilen**")
    
    # Veriyi grafik için hazırlama (Gruplama ve Melt işlemi)
    comp_data = filtered_df.groupby('state')[['Old_Cost', 'Proposed_Budget']].sum().reset_index()
    comp_data_melted = comp_data.melt(id_vars='state', var_name='Tip', value_name='Tutar ($)')
    # İsimleri Türkçeleştir
    comp_data_melted['Tip'] = comp_data_melted['Tip'].replace({'Old_Cost': '2025 Gerçekleşen', 'Proposed_Budget': '2026 Önerilen'})
    
    fig_comp = px.bar(comp_data_melted, x='state', y='Tutar ($)', color='Tip', barmode='group',
                      title="Eyalet Bütçe Kıyaslaması", labels={'state': 'Eyalet', 'Tip': 'Harcama Türü'},
                      color_discrete_map={'2025 Gerçekleşen': '#95a5a6', '2026 Önerilen': '#3498db'}) # Gri vs Mavi
    
    st.plotly_chart(fig_comp, use_container_width=True)

with col2:
    # GRAFİK 2: TIER PASTA GRAFİĞİ
    st.markdown("**Önerilen Bütçenin Tier Dağılımı**")
    pie_data = filtered_df.groupby('Segment')['Proposed_Budget'].sum().reset_index()
    fig_pie = px.pie(pie_data, values='Proposed_Budget', names='Segment', hole=0.4,
                  title="Tier Segment Payları (Seçili Filtre)",
                  color_discrete_map={'Tier 1 (Yildiz)': '#2ecc71', 'Tier 2 (Standart)': '#f1c40f', 'Tier 3 (Dusuk)': '#e74c3c'})
    fig_pie.update_traces(textposition='inside', textinfo='percent+label')
    st.plotly_chart(fig_pie, use_container_width=True)

# --- DETAY TABLO ---
st.divider()
st.subheader("📄 Operasyonel Plan Detayı (Filtreli)")

# Tabloyu hazırlama
display_df = filtered_df[['state', 'month', 'Segment', 'Old_Cost', 'Old_Sales', 'Proposed_Budget', 'Predicted_Sales']].copy()
display_df.columns = ['Eyalet', 'Ay', 'Segment', '2025 Maliyet ($)', '2025 Satış ($)', '2026 Önerilen ($)', '2026 Tahmin ($)']

# Formatlama (Daha şık görünüm için opsiyonel)
st.dataframe(display_df.sort_values(['Eyalet', 'Ay']).style.format({
    '2025 Maliyet ($)': '${:,.0f}',
    '2025 Satış ($)': '${:,.0f}',
    '2026 Önerilen ($)': '${:,.0f}',
    '2026 Tahmin ($)': '${:,.0f}'
}), use_container_width=True)

if filtered_df.empty:
    st.warning("⚠️ Seçilen filtre kriterlerine uygun veri bulunamadı.")

