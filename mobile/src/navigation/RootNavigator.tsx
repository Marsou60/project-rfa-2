import React, { useLayoutEffect, useRef, useState } from 'react';
import { ActivityIndicator, StyleSheet, View } from 'react-native';
import { NavigationContainer, DarkTheme } from '@react-navigation/native';
import { createNativeStackNavigator } from '@react-navigation/native-stack';
import { createBottomTabNavigator } from '@react-navigation/bottom-tabs';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { useAuth } from '../auth/AuthContext';
import { useAdherentAlertBadge } from '../screens/useAdherentAlertBadge';
import { useNetworkDashboard } from '../api/networkStore';
import { Icon, IconName } from '../components/Icon';
import { colors } from '../theme';
import { LoginScreen } from '../screens/LoginScreen';
import { VitrineHomeScreen } from '../screens/VitrineHomeScreen';
import { VitrineNetworkScreen } from '../screens/VitrineNetworkScreen';
import { VitrineContactScreen } from '../screens/VitrineContactScreen';
import { AccountScreen } from '../screens/AccountScreen';
import { OpeningAdAdminScreen } from '../screens/OpeningAdAdminScreen';
import { AdherentAlertsScreen } from '../screens/AdherentAlertsScreen';
import { UnionHomeScreen } from '../screens/UnionHomeScreen';
import { ClientsScreen } from '../screens/ClientsScreen';
import { ClientRfaScreen } from '../screens/ClientRfaScreen';
import { RankDetailScreen } from '../screens/RankDetailScreen';
import { BrandDetailScreen } from '../screens/BrandDetailScreen';
import { FilteredClientsScreen } from '../screens/FilteredClientsScreen';
import { AnalysesScreen } from '../screens/AnalysesScreen';
import { AlertsScreen } from '../screens/AlertsScreen';
import { AdherentHomeScreen } from '../screens/AdherentHomeScreen';
import { AdherentRfaScreen } from '../screens/AdherentRfaScreen';
import { MonUnionScreen } from '../screens/MonUnionScreen';
import { SliceDetailScreen } from '../screens/SliceDetailScreen';
import { MapScreen } from '../screens/MapScreen';
import { PartnersScreen } from '../screens/PartnersScreen';
import { mapDemoEnabled } from '../map/demoMode';
import { AppArea, locationFromNav } from './appLocation';
import { applyNavLocation } from './applyNavLocation';
import { installWebHistory, notifyWebHistory } from './webHistory';
import { OpeningAdGate } from '../components/OpeningAdGate';

const Tab = createBottomTabNavigator();
const Stack = createNativeStackNavigator();

const navTheme = {
  ...DarkTheme,
  colors: {
    ...DarkTheme.colors,
    background: colors.bg,
    primary: colors.orange,
    card: colors.bgElevated,
    text: colors.white,
    border: colors.cardBorder,
    notification: colors.orange,
  },
};

function useTabScreenOptions() {
  const insets = useSafeAreaInsets();
  // Pixel / Android 3-button nav : laisser de la place sous la tab bar
  const bottomPad = Math.max(insets.bottom, 10);
  return {
    headerStyle: { backgroundColor: colors.bgElevated },
    headerTintColor: colors.white,
    headerShadowVisible: false,
    tabBarStyle: {
      backgroundColor: colors.bg,
      borderTopColor: colors.orange,
      borderTopWidth: 1,
      height: 62 + bottomPad,
      paddingTop: 8,
      paddingBottom: bottomPad,
    },
    tabBarActiveTintColor: colors.orange,
    tabBarInactiveTintColor: colors.muted,
    tabBarLabelStyle: { fontSize: 12, fontWeight: '800' as const },
    tabBarBadgeStyle: { backgroundColor: colors.red, fontSize: 10, color: colors.white },
  } as const;
}

function tabIcon(active: IconName, inactive: IconName) {
  return ({ focused, color }: { focused: boolean; color: string }) => (
    <Icon name={focused ? active : inactive} size={24} color={color} />
  );
}

const detailScreenOptions = {
  headerShown: false as const,
  headerStyle: { backgroundColor: colors.bgElevated },
  headerTintColor: colors.white,
  headerShadowVisible: false,
};

function PublicTabs() {
  const screenOptions = useTabScreenOptions();

  return (
    <Tab.Navigator screenOptions={screenOptions}>
      <Tab.Screen
        name="Accueil"
        component={VitrineHomeScreen}
        options={{
          headerShown: false,
          tabBarLabel: 'Accueil',
          tabBarIcon: tabIcon('home', 'home-outline'),
        }}
      />
      <Tab.Screen
        name="Reseau"
        component={VitrineNetworkScreen}
        options={{
          headerShown: false,
          tabBarLabel: 'Réseau',
          tabBarIcon: tabIcon('grid', 'grid-outline'),
        }}
      />
      <Tab.Screen
        name="Rejoindre"
        component={VitrineContactScreen}
        options={{
          headerShown: false,
          tabBarLabel: 'Rejoindre',
          tabBarIcon: tabIcon('mail', 'mail-outline'),
        }}
      />
    </Tab.Navigator>
  );
}

function PublicStack() {
  return (
    <Stack.Navigator>
      <Stack.Screen name="PublicTabs" component={PublicTabs} options={{ headerShown: false }} />
      <Stack.Screen
        name="Connexion"
        component={LoginScreen}
        options={{ headerShown: false }}
      />
    </Stack.Navigator>
  );
}

function UnionTabs() {
  const { dash } = useNetworkDashboard();
  const nCrit = dash?.alertes?.n_crit || 0;
  const screenOptions = useTabScreenOptions();

  return (
    <Tab.Navigator screenOptions={screenOptions}>
      <Tab.Screen
        name="Accueil"
        component={UnionHomeScreen}
        options={{
          headerShown: false,
          tabBarLabel: 'Accueil',
          tabBarIcon: tabIcon('home', 'home-outline'),
        }}
      />
      <Tab.Screen
        name="Adherents"
        component={ClientsScreen}
        options={{
          headerShown: false,
          tabBarLabel: 'Adhérents',
          tabBarIcon: tabIcon('people', 'people-outline'),
        }}
      />
      <Tab.Screen
        name="Carte"
        component={MapScreen}
        options={{
          headerShown: false,
          tabBarLabel: 'Carte',
          tabBarIcon: tabIcon('map', 'map-outline'),
        }}
      />
      <Tab.Screen
        name="Analyses"
        component={AnalysesScreen}
        options={{
          headerShown: false,
          tabBarLabel: 'Analyses',
          tabBarIcon: tabIcon('stats-chart', 'stats-chart-outline'),
        }}
      />
      <Tab.Screen
        name="Alertes"
        component={AlertsScreen}
        options={{
          headerShown: false,
          tabBarLabel: 'Alertes',
          tabBarBadge: nCrit ? nCrit : undefined,
          tabBarIcon: tabIcon('notifications', 'notifications-outline'),
        }}
      />
      <Tab.Screen
        name="Compte"
        component={AccountScreen}
        options={{
          headerShown: false,
          tabBarLabel: 'Compte',
          tabBarIcon: tabIcon('person-circle', 'person-circle-outline'),
        }}
      />
    </Tab.Navigator>
  );
}

function AdherentTabs() {
  const { user } = useAuth();
  const alertBadge = useAdherentAlertBadge(user?.linked_code_union, user?.linked_groupe);
  const screenOptions = useTabScreenOptions();

  return (
    <Tab.Navigator screenOptions={screenOptions}>
      <Tab.Screen
        name="Accueil"
        component={AdherentHomeScreen}
        options={{
          headerShown: false,
          tabBarLabel: 'Accueil',
          tabBarIcon: tabIcon('home', 'home-outline'),
        }}
      />
      <Tab.Screen
        name="RFA"
        component={AdherentRfaScreen}
        options={{
          headerShown: false,
          tabBarLabel: 'Ma RFA',
          tabBarIcon: tabIcon('cash', 'cash-outline'),
        }}
      />
      <Tab.Screen
        name="Alertes"
        component={AdherentAlertsScreen}
        options={{
          headerShown: false,
          tabBarLabel: 'Alertes',
          tabBarBadge: alertBadge,
          tabBarIcon: tabIcon('notifications', 'notifications-outline'),
        }}
      />
      <Tab.Screen
        name="MonUnion"
        component={MonUnionScreen}
        options={{
          headerShown: false,
          tabBarLabel: 'Mon Union',
          tabBarIcon: tabIcon('people-circle', 'people-circle-outline'),
        }}
      />
      <Tab.Screen
        name="Compte"
        component={AccountScreen}
        options={{
          headerShown: false,
          tabBarLabel: 'Compte',
          tabBarIcon: tabIcon('person-circle', 'person-circle-outline'),
        }}
      />
    </Tab.Navigator>
  );
}

function DemoStack() {
  return (
    <Stack.Navigator>
      <Stack.Screen name="CarteDemo" component={MapScreen} options={{ headerShown: false }} />
    </Stack.Navigator>
  );
}

function UnionStack() {
  return (
    <Stack.Navigator>
      <Stack.Screen name="UnionTabs" component={UnionTabs} options={{ headerShown: false }} />
      <Stack.Screen
        name="PubOuverture"
        component={OpeningAdAdminScreen}
        options={{ headerShown: false }}
      />
      <Stack.Screen
        name="ClientRfa"
        component={ClientRfaScreen}
        options={{ title: 'Fiche', ...detailScreenOptions }}
      />
      <Stack.Screen
        name="RankDetail"
        component={RankDetailScreen}
        options={({ route }: any) => ({
          title: route?.params?.title || 'Classement',
          ...detailScreenOptions,
        })}
      />
      <Stack.Screen
        name="BrandDetail"
        component={BrandDetailScreen}
        options={({ route }: any) => ({
          title: route?.params?.marque || 'Marque',
          ...detailScreenOptions,
        })}
      />
      <Stack.Screen
        name="FilteredClients"
        component={FilteredClientsScreen}
        options={({ route }: any) => ({
          title: route?.params?.title || 'Clients',
          ...detailScreenOptions,
        })}
      />
      <Stack.Screen
        name="SliceDetail"
        component={SliceDetailScreen}
        options={({ route }: any) => ({
          title: route?.params?.title || 'Plateforme',
          ...detailScreenOptions,
        })}
      />
      <Stack.Screen
        name="Partenaires"
        component={PartnersScreen}
        options={{ headerShown: false }}
      />
    </Stack.Navigator>
  );
}

function AdherentStack() {
  return (
    <Stack.Navigator>
      <Stack.Screen name="AdherentTabs" component={AdherentTabs} options={{ headerShown: false }} />
      <Stack.Screen
        name="SliceDetail"
        component={SliceDetailScreen}
        options={({ route }: any) => ({
          title: route?.params?.title || 'Plateforme',
          ...detailScreenOptions,
        })}
      />
    </Stack.Navigator>
  );
}

export function RootNavigator() {
  const { user, loading, isUnion, isAdherent } = useAuth();
  const navRef = useRef<any>(null);
  const [navReady, setNavReady] = useState(false);
  const area: AppArea = !user
    ? mapDemoEnabled
      ? 'demo'
      : 'public'
    : isUnion || (!isAdherent && String(user.role || '').toUpperCase() === 'ADMIN')
      ? 'union'
      : 'adherent';
  const areaRef = useRef(area);
  areaRef.current = area;

  useLayoutEffect(() => {
    if (loading || !navReady) return undefined;
    const nav = navRef.current;
    if (!nav?.getRootState) return undefined;
    return installWebHistory({
      getArea: () => areaRef.current,
      getLocation: () => locationFromNav(nav.getRootState(), areaRef.current),
      applyLocation: (loc) => applyNavLocation(nav, loc),
    });
  }, [area, loading, navReady]);

  if (loading) {
    return (
      <View style={styles.boot}>
        <ActivityIndicator size="large" color={colors.orange} />
      </View>
    );
  }

  let stack = <PublicStack />;
  if (!user && mapDemoEnabled) stack = <DemoStack />;
  else if (user) stack = area === 'union' ? <UnionStack /> : <AdherentStack />;

  return (
    <>
      <NavigationContainer
        ref={navRef}
        theme={navTheme}
        onReady={() => setNavReady(true)}
        onStateChange={() => notifyWebHistory()}
      >
        {stack}
      </NavigationContainer>
      {user ? <OpeningAdGate /> : null}
    </>
  );
}

const styles = StyleSheet.create({
  boot: { flex: 1, alignItems: 'center', justifyContent: 'center', backgroundColor: colors.bg },
});
