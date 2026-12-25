import { Stack } from 'expo-router';
import { StatusBar } from 'expo-status-bar';

export default function Layout() {
  return <><StatusBar style="light"/><Stack screenOptions={{
    headerStyle:{backgroundColor:'#191b34'}, headerTintColor:'#ffffff',
    contentStyle:{backgroundColor:'#111326'}
  }}/></>;
}
