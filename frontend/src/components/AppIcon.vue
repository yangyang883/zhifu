<script setup lang="ts">
import { Compass, Plus, MessageSquare, BookOpen, History, Settings2, PanelLeftClose, PanelLeftOpen, GraduationCap, Sparkles, Send, ArrowUp, Check, X, ChevronDown, ChevronRight, CircleHelp, ShieldCheck, Bookmark, Brain, Layers, BarChart3, CircleAlert, ExternalLink, Trash2, LoaderCircle, Menu, FileText, GitCompareArrows, RotateCcw, Download, ListChecks, Search, UserRound, Pencil, LogIn, LogOut, ArrowLeft, Lock, Eye, EyeOff } from 'lucide-vue-next'
const icons={Compass,Plus,MessageSquare,BookOpen,History,Settings2,PanelLeftClose,PanelLeftOpen,GraduationCap,Sparkles,Send,ArrowUp,Check,X,ChevronDown,ChevronRight,CircleHelp,ShieldCheck,Bookmark,Brain,Layers,BarChart3,CircleAlert,ExternalLink,Trash2,LoaderCircle,Menu,FileText,GitCompareArrows,RotateCcw,Download,ListChecks,Search,UserRound,Pencil,LogIn,LogOut,ArrowLeft,Lock,Eye,EyeOff}
defineProps<{name:keyof typeof icons;size?:number}>()
</script>
<template><component :is="icons[name]" :size="size || 18" :stroke-width="1.7" aria-hidden="true" /></template>
